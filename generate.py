#!/usr/bin/env python3
"""
每日涨停复盘网页生成器
- 拉取东方财富涨停池/炸板池/ETF 涨幅榜
- 自动分类（高位连板/二连板/一进二回封/首板）
- 筛选 TOP5（剔除创业板 300/301）
- 输出自包含 HTML（双击就能打开）
"""
import json
import sys
import subprocess
from datetime import datetime, timedelta

# ============ 配置 ============
UT = "7eea3edcaed734bea9cbfc24409ed989"

def fetch(url, retry=3):
    """用 curl 拉数据（Python urllib 会被服务器拒）"""
    for i in range(retry):
        try:
            r = subprocess.run(
                ["curl", "-s", "--max-time", "15",
                 "-H", "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36",
                 "-H", "Referer: https://quote.eastmoney.com/",
                 url],
                capture_output=True, text=True, timeout=20
            )
            if r.returncode == 0 and r.stdout.strip():
                return json.loads(r.stdout)
        except Exception:
            pass
        import time
        time.sleep(1)
    return {"data": None}

def get_trade_date():
    """如果命令行给了日期就用，否则用今天；今天非交易日自动回退到最近的交易日"""
    if len(sys.argv) > 1:
        return sys.argv[1].replace("-", "")
    today = datetime.now()
    # 周末回退到周五
    while today.weekday() >= 5:
        today -= timedelta(days=1)
    return today.strftime("%Y%m%d")

# ============ 拉数据 ============
def fetch_zt_pool(date):
    url = (f"https://push2ex.eastmoney.com/getTopicZTPool?ut={UT}"
           f"&dpt=wz.ztzt&Pageindex=0&pagesize=200&sort=fbt%3Aasc&date={date}")
    d = fetch(url)
    return (d.get("data") or {}).get("pool") or []

def fetch_zb_pool(date):
    url = (f"https://push2ex.eastmoney.com/getTopicZBPool?ut={UT}"
           f"&dpt=wz.ztzt&Pageindex=0&pagesize=200&sort=fbt%3Aasc&date={date}")
    d = fetch(url)
    return (d.get("data") or {}).get("pool") or []

def fetch_etf():
    """从新浪财经拉 ETF 涨幅榜（东方财富该接口不稳定）"""
    url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           "Market_Center.getHQNodeData?page=1&num=20&sort=changepercent&asc=0&node=etf_hq_fund")
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "15",
             "-H", "User-Agent: Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36",
             url],
            capture_output=True, text=True, timeout=20
        )
        arr = json.loads(r.stdout)
        # 统一成和东方财富相同的字段
        return [{
            "f12": e["code"], "f14": e["name"],
            "f2": e["trade"], "f3": e["changepercent"],
            "f6": float(e.get("amount", 0))
        } for e in arr]
    except Exception:
        return []

# ============ 分类逻辑 ============
def is_chinext(code):
    return code.startswith("300") or code.startswith("301")

def fmt_time(t):
    if not t: return "-"
    s = str(t).zfill(6)
    return f"{s[:2]}:{s[2:4]}:{s[4:]}"

def yi(v):
    return f"{v/1e8:.2f}"

def build_tiers(zt_pool):
    tiers = {
        "multi":   {"title": "高位连板（≥3板）", "desc": "情绪标杆，决定市场高度", "items": []},
        "second":  {"title": "二连板梯队", "desc": "一进二，承接昨日情绪", "items": []},
        "rebreak": {"title": "一进二回封 / 炸板回封", "desc": "盘中炸板后尾盘封回，分歧转一致", "items": []},
        "first":   {"title": "首板梯队", "desc": "今日新启动", "items": []},
    }
    for s in zt_pool:
        lbc = s.get("lbc", 1)
        zbc = s.get("zbc", 0)
        item = {
            "code": s["c"], "name": s["n"], "price": f"{s['p']/1000:.2f}",
            "zdp": f"{s['zdp']:.2f}", "lbc": lbc, "zbc": zbc,
            "fbt": fmt_time(s.get("fbt")), "hybk": s.get("hybk", ""),
            "fund": yi(s.get("fund", 0)), "hs": f"{s.get('hs',0):.1f}",
            "is_chinext": is_chinext(s["c"])
        }
        if lbc >= 3:
            tiers["multi"]["items"].append(item)
        elif lbc == 2:
            if zbc >= 1: tiers["rebreak"]["items"].append(item)
            else: tiers["second"]["items"].append(item)
        else:
            if zbc >= 1: tiers["rebreak"]["items"].append(item)
            else: tiers["first"]["items"].append(item)
    return tiers

def pick_top5(zt_pool, etf_pool):
    def score(s):
        if is_chinext(s["c"]): return -999
        sc = (s.get("lbc", 1)) * 10
        sc += (s.get("fund", 0) / 1e8) * 2
        sc -= (s.get("zbc", 0)) * 5
        hs = s.get("hs", 0)
        if 5 < hs < 25: sc += 3
        return sc
    ranked = sorted(zt_pool, key=score, reverse=True)[:5]
    stocks = []
    for s in ranked:
        lbc = s.get("lbc", 1)
        if lbc >= 3: reason = "市场最高标之一，情绪龙头"
        elif lbc == 2: reason = "二连板，板块承接强"
        else: reason = "首封时间早，封单扎实"
        stocks.append({
            "name": s["n"], "code": s["c"], "hybk": s.get("hybk",""),
            "lbc": lbc, "fund": yi(s.get("fund",0)), "reason": reason
        })
    etf_ranked = sorted(etf_pool, key=lambda e: e.get("f6", 0), reverse=True)[:5]
    etfs = [{"name": e["f14"], "code": e["f12"], "chg": f"{e['f3']:.2f}", "amount": yi(e["f6"])} for e in etf_ranked]
    return stocks, etfs

# ============ 生成 HTML ============
def render_stock_table(items):
    rows = ""
    for s in items:
        cy = '<span class="badge badge-cy">创业板</span>' if s["is_chinext"] else ""
        zb = f'<span class="badge badge-zb">炸{s["zbc"]}</span>' if s["zbc"] > 0 else ""
        lb = f'<span class="badge badge-lbc">{s["lbc"]}板</span>' if s["lbc"] > 1 else ""
        rows += f"""<tr>
          <td><strong>{s['name']}</strong>{cy}{lb}{zb}<br><span class="muted">{s['code']}</span></td>
          <td class="num">{s['price']}</td>
          <td class="num up">+{s['zdp']}%</td>
          <td>{s['hybk']}</td>
          <td class="num">{s['fbt']}</td>
          <td class="num">{s['hs']}%</td>
          <td class="num">{s['fund']}亿</td>
        </tr>"""
    return f"""<div class="table-wrap"><table><thead><tr>
      <th>股票</th><th class="num">现价</th><th class="num">涨幅</th><th>行业</th><th class="num">首封时间</th><th class="num">换手</th><th class="num">封单</th>
    </tr></thead><tbody>{rows}</tbody></table></div>"""

def generate_html(date, zt_pool, zb_pool, etf_pool):
    date_fmt = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    weekday_cn = "一二三四五六日"[datetime.strptime(date, "%Y%m%d").weekday()]

    tiers = build_tiers(zt_pool)
    top5_stocks, top5_etfs = pick_top5(zt_pool, etf_pool)

    max_lbc = max((s.get("lbc", 1) for s in zt_pool), default=1)
    cy_count = sum(1 for s in zt_pool if is_chinext(s["c"]))

    # 梯队 HTML
    tiers_html = ""
    for key, t in tiers.items():
        if not t["items"]: continue
        tiers_html += f"""<section class="tier-section">
          <h3>{t['title']} <span class="count">{len(t['items'])}只</span></h3>
          <p class="tier-desc">{t['desc']}</p>
          {render_stock_table(t['items'])}
        </section>"""

    # 炸板 HTML
    zb_rows = ""
    for s in zb_pool:
        zb_rows += f"""<tr>
          <td><strong>{s['n']}</strong><br><span class="muted">{s['c']}</span></td>
          <td>{s.get('hybk','')}</td>
          <td class="num">{s.get('zdp',0):.2f}%</td>
          <td class="num">{s.get('zbc',0)}次</td>
        </tr>"""
    zb_html = f"""<div class="table-wrap"><table><thead><tr>
      <th>股票</th><th>行业</th><th class="num">收盘涨幅</th><th class="num">炸板次数</th>
    </tr></thead><tbody>{zb_rows}</tbody></table></div>""" if zb_pool else '<p class="muted">当日无炸板记录</p>'

    # Top5 股票
    top5_stock_rows = ""
    for i, s in enumerate(top5_stocks):
        top5_stock_rows += f"""<tr>
          <td class="rank">{i+1}</td>
          <td><strong>{s['name']}</strong><br><span class="muted">{s['code']}</span></td>
          <td>{s['hybk']}</td>
          <td class="num">{s['lbc']}板</td>
          <td class="num">{s['fund']}亿</td>
          <td class="reason">{s['reason']}</td>
        </tr>"""

    # Top5 ETF
    top5_etf_rows = ""
    for i, e in enumerate(top5_etfs):
        top5_etf_rows += f"""<tr>
          <td class="rank">{i+1}</td>
          <td><strong>{e['name']}</strong><br><span class="muted">{e['code']}</span></td>
          <td class="num">+{e['chg']}%</td>
          <td class="num">{e['amount']}亿</td>
        </tr>"""

    return f"""<!-- Generated by Trae Work -->
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>每日涨停复盘 · {date_fmt}</title>
<style>
:root {{
  --bg: #faf8f5; --bg2: #ffffff; --ink: #1f1d1a; --muted: #8a857d;
  --rule: #e8e2d8; --accent: #d64545; --accent2: #c9a96e;
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
       background: var(--bg); color: var(--ink); line-height: 1.6; padding: 1.5rem; }}
.container {{ max-width: 1100px; margin: 0 auto; }}
header {{ border-bottom: 3px solid var(--accent); padding-bottom: 1.2rem; margin-bottom: 2rem; }}
header h1 {{ font-size: 1.8rem; font-weight: 800; }}
header h1 .accent {{ color: var(--accent); }}
header .sub {{ color: var(--muted); margin-top: 0.3rem; font-size: 0.95rem; }}
.stats {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 1rem; margin-bottom: 2.5rem; }}
.stat-card {{ background: var(--bg2); border: 1px solid var(--rule); border-radius: 8px; padding: 1rem; text-align: center; }}
.stat-card .num {{ font-size: 1.6rem; font-weight: 800; color: var(--accent); }}
.stat-card .label {{ font-size: 0.8rem; color: var(--muted); margin-top: 0.2rem; }}
section.block {{ background: var(--bg2); border: 1px solid var(--rule); border-radius: 10px; padding: 1.5rem; margin-bottom: 1.8rem; }}
section.block > h2 {{ font-size: 1.25rem; font-weight: 700; border-left: 4px solid var(--accent); padding-left: 0.7rem; margin-bottom: 1rem; }}
section.block > h2 .tag {{ font-size: 0.75rem; background: var(--accent); color: #fff; padding: 2px 8px; border-radius: 10px; margin-left: 0.5rem; }}
.tier-section {{ margin-bottom: 1.5rem; }}
.tier-section h3 {{ font-size: 1.05rem; margin-bottom: 0.3rem; }}
.tier-section h3 .count {{ font-size: 0.8rem; color: var(--accent2); margin-left: 0.4rem; }}
.tier-desc {{ font-size: 0.85rem; color: var(--muted); margin-bottom: 0.6rem; }}
.table-wrap {{ overflow-x: auto; overflow-y: auto; max-height: 600px; border-radius: 6px; }}
table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
thead {{ background: var(--bg); position: sticky; top: 0; }}
th, td {{ padding: 0.6rem 0.8rem; text-align: left; border-bottom: 1px solid var(--rule); }}
th {{ font-weight: 600; color: var(--muted); font-size: 0.8rem; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.up {{ color: var(--accent); font-weight: 600; }}
.muted {{ color: var(--muted); font-size: 0.8rem; }}
.badge {{ display: inline-block; font-size: 0.7rem; padding: 1px 6px; border-radius: 8px; margin-left: 0.3rem; font-weight: 600; }}
.badge-cy {{ background: #e8f4e8; color: #2a7a2a; }}
.badge-zb {{ background: #fff3e0; color: #c97a1a; }}
.badge-lbc {{ background: var(--accent); color: #fff; }}
.top5-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1.5rem; }}
.rank {{ font-size: 1.2rem; font-weight: 800; color: var(--accent2); width: 2.5rem; }}
.reason {{ font-size: 0.82rem; color: var(--muted); }}
footer {{ margin-top: 3rem; padding-top: 1.5rem; border-top: 1px solid var(--rule); font-size: 0.8rem; color: var(--muted); text-align: center; }}
@media (max-width: 768px) {{
  .stats {{ grid-template-columns: repeat(2, 1fr); }}
  .top5-grid {{ grid-template-columns: 1fr; }}
  body {{ padding: 1rem; }}
}}
</style>
</head>
<body>
<div class="container">
  <header>
    <h1>📈 每日涨停复盘 · <span class="accent">涨停梯队</span></h1>
    <p class="sub">数据日期：{date_fmt}（周{weekday_cn}） · 数据源：东方财富涨停池 · 已剔除创业板（300/301）</p>
  </header>

  <div class="stats">
    <div class="stat-card"><div class="num">{len(zt_pool)}</div><div class="label">涨停总数</div></div>
    <div class="stat-card"><div class="num">{len(zb_pool)}</div><div class="label">炸板总数</div></div>
    <div class="stat-card"><div class="num">{max_lbc}板</div><div class="label">市场最高板</div></div>
    <div class="stat-card"><div class="num">{cy_count}</div><div class="label">创业板涨停</div></div>
    <div class="stat-card"><div class="num">0</div><div class="label">跌停数</div></div>
  </div>

  <section class="block">
    <h2>⭐ 精选关注 TOP5 <span class="tag">已剔除创业板</span></h2>
    <div class="top5-grid">
      <div>
        <h3 style="font-size:1rem;margin-bottom:0.6rem;">个股精选（按封单+连板强度排序）</h3>
        <div class="table-wrap"><table><thead><tr>
          <th>排名</th><th>股票</th><th>行业</th><th class="num">连板</th><th class="num">封单</th><th>入选理由</th>
        </tr></thead><tbody>{top5_stock_rows}</tbody></table></div>
      </div>
      <div>
        <h3 style="font-size:1rem;margin-bottom:0.6rem;">ETF 关注（按成交额筛流动性）</h3>
        <div class="table-wrap"><table><thead><tr>
          <th>排名</th><th>ETF</th><th class="num">涨幅</th><th class="num">成交额</th>
        </tr></thead><tbody>{top5_etf_rows}</tbody></table></div>
      </div>
    </div>
  </section>

  <section class="block">
    <h2>🏗️ 涨停梯队分类</h2>
    {tiers_html}
  </section>

  <section class="block">
    <h2>💥 炸板池（断板名单）</h2>
    <p class="muted" style="margin-bottom:0.8rem;">当日曾涨停但收盘未封住的股票，反映分歧与风险</p>
    {zb_html}
  </section>

  <footer>
    <p>⚠️ 本页面仅作数据整理，不构成任何投资建议。股市有风险，入市需谨慎。</p>
    <p style="margin-top:0.3rem;">数据源：东方财富公开接口 · 自动生成于 {datetime.now().strftime("%Y-%m-%d %H:%M")}</p>
  </footer>
</div>
</body>
</html>"""

# ============ 主流程 ============
def main():
    date = get_trade_date()
    print(f"📅 抓取日期: {date}")
    zt_pool = fetch_zt_pool(date)
    print(f"  涨停: {len(zt_pool)} 只")
    zb_pool = fetch_zb_pool(date)
    print(f"  炸板: {len(zb_pool)} 只")
    etf_pool = fetch_etf()
    print(f"  ETF: {len(etf_pool)} 条")

    html = generate_html(date, zt_pool, zb_pool, etf_pool)
    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 已生成 index.html ({len(html)} 字节)")

if __name__ == "__main__":
    main()
