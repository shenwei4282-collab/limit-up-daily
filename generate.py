#!/usr/bin/env python3
"""
每日涨停复盘网页生成器
- 拉取东方财富涨停池/炸板池/ETF 涨幅榜
- 自动分类（高位连板/二连板/一进二回封/首板）
- 筛选 TOP5（剔除创业板 300/301）
- 输出自包含 HTML（双击就能打开）
"""
import json
import math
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

# 大盘指数白名单
BROAD_INDEX_LIST = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000688", "科创50"),
    ("sh000300", "沪深300"),
    ("sh000905", "中证500"),
    ("sh000852", "中证1000"),
]

def fetch_broad_index():
    """拉大盘指数实时行情"""
    codes = ",".join(c for c, _ in BROAD_INDEX_LIST)
    url = f"https://hq.sinajs.cn/list={codes}"
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "10",
             "-H", "User-Agent: Mozilla/5.0",
             "-H", "Referer: https://finance.sina.com.cn",
             url],
            capture_output=True, timeout=15
        )
        text = r.stdout.decode("gbk", errors="ignore")
        results = []
        name_map = dict(BROAD_INDEX_LIST)
        for line in text.strip().split("\n"):
            if "=" not in line:
                continue
            try:
                var_part, data_part = line.split("=", 1)
                code = var_part.replace("var hq_str_", "").strip()
                data = data_part.strip('";\n ').split(",")
                if len(data) < 4:
                    continue
                current = float(data[3])
                prev_close = float(data[2])
                chg = (current - prev_close) / prev_close * 100 if prev_close > 0 else 0
                results.append({
                    "code": code,
                    "name": name_map.get(code, data[0]),
                    "price": current,
                    "chg": round(chg, 2),
                })
            except Exception:
                continue
        return results
    except Exception:
        return []

# 宽基指数 ETF 白名单（代码 → 显示名）
BROAD_ETF_LIST = [
    ("sh510050", "上证50ETF"),
    ("sh510300", "沪深300ETF"),
    ("sh510500", "中证500ETF"),
    ("sh588000", "科创50ETF"),
    ("sz159915", "创业板ETF"),
    ("sh512100", "中证1000ETF"),
    ("sh588800", "科创100ETF"),
    ("sz159901", "深证100ETF"),
    ("sh510880", "红利ETF"),
    ("sh513100", "纳指ETF"),
    ("sh513500", "标普500ETF"),
    ("sh513180", "恒生科技ETF"),
]

def fetch_broad_etf():
    """拉宽基指数 ETF 实时行情"""
    codes = ",".join(c for c, _ in BROAD_ETF_LIST)
    url = f"https://hq.sinajs.cn/list={codes}"
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "10",
             "-H", "User-Agent: Mozilla/5.0",
             "-H", "Referer: https://finance.sina.com.cn",
             url],
            capture_output=True, timeout=15
        )
        # 新浪返回 GBK 编码
        text = r.stdout.decode("gbk", errors="ignore")
        results = []
        name_map = dict(BROAD_ETF_LIST)
        for line in text.strip().split("\n"):
            if "=" not in line:
                continue
            try:
                var_part, data_part = line.split("=", 1)
                code = var_part.replace("var hq_str_", "").strip()
                data = data_part.strip('";\n ').split(",")
                if len(data) < 4:
                    continue
                prev_close = float(data[2])
                current = float(data[3])
                chg = (current - prev_close) / prev_close * 100 if prev_close > 0 else 0
                results.append({
                    "code": code,
                    "name": name_map.get(code, data[0]),
                    "price": current,
                    "chg": round(chg, 2),
                })
            except Exception:
                continue
        return results
    except Exception:
        return []

# 热门概念关键词白名单（只保留打板圈关注的概念，过滤掉无关的）
CONCEPT_WHITELIST = [
    "华为", "鸿蒙", "昇腾", "鲲鹏", "信创", "国产软件", "网络安全", "数据安全",
    "算力", "数据中心", "云计算", "AI", "人工智能", "大模型", "芯片", "半导体",
    "消费电子", "苹果", "机器人", "新能源", "光伏", "锂电池", "军工", "航天",
    "医药", "中药", "白酒", "食品", "零售", "房地产", "基建", "一带一路",
    "国企改革", "央企", "东数西算", "区块链", "数字货币", "元宇宙",
]

def fetch_concepts(code):
    """查询单只股票所属的概念板块名称（只返回白名单内的热门概念）"""
    suffix = "SH" if code.startswith("6") else "SZ"
    url = (f"https://datacenter.eastmoney.com/securities/api/data/v1/get?"
           f"reportName=RPT_F10_CORETHEME_BOARDTYPE&columns=BOARD_NAME"
           f"&pageNumber=1&pageSize=20&filter=(SECUCODE%3D%22{code}.{suffix}%22)")
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "8",
             "-H", "User-Agent: Mozilla/5.0",
             "-H", "Referer: https://data.eastmoney.com/",
             url],
            capture_output=True, text=True, timeout=12
        )
        d = json.loads(r.stdout)
        rows = (d.get("result") or {}).get("data") or []
        concepts = []
        for row in rows:
            name = row.get("BOARD_NAME", "")
            # 只保留白名单内的热门概念
            for kw in CONCEPT_WHITELIST:
                if kw in name:
                    concepts.append(name)
                    break
        return list(set(concepts))  # 去重
    except Exception:
        return []

def build_concept_groups(zt_pool):
    """按概念板块分组涨停股（只保留主板）"""
    groups = {}
    for s in zt_pool:
        if is_chinext(s["c"]):
            continue
        concepts = fetch_concepts(s["c"])
        for c in concepts:
            groups.setdefault(c, []).append(s)
    # 只保留有2只以上涨停股的概念（有集群效应的）
    groups = {k: v for k, v in groups.items() if len(v) >= 2}
    # 按涨停数量排序
    return dict(sorted(groups.items(), key=lambda x: -len(x[1])))

def fetch_up5_pool():
    """
    拉取"近5日连续上涨"的候选池：
    1. 从新浪拉今日涨幅榜前 200 名（候选池）
    2. 剔除创业板、科创板、ST、涨停股
    3. 对每只股票拉近 10 天日 K 线，判断是否连续 5 天收阳
    4. 综合评分（连涨天数、累计涨幅、换手、流通市值）筛出 Top5
    """
    # 新浪该接口每页最多返回 100 条，单页在涨停多的日子会把候选挤掉，故取多页
    pool = []
    for page in range(1, 5):
        url = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
               f"Market_Center.getHQNodeData?page={page}&num=100&sort=changepercent&asc=0&node=hs_a")
        try:
            r = subprocess.run(
                ["curl", "-s", "--max-time", "15",
                 "-H", "User-Agent: Mozilla/5.0", url],
                capture_output=True, text=True, timeout=20
            )
            rows = json.loads(r.stdout)
            if not rows:
                break
            pool.extend(rows)
        except Exception:
            break

    cleaned = []
    for s in pool:
        code = s["code"]
        if code.startswith(("300", "301", "688", "8", "4", "9")):
            continue
        if "ST" in s["name"] or "退" in s["name"]:
            continue
        if s["changepercent"] >= 9.5:
            continue
        if s["changepercent"] <= 0:
            continue
        cleaned.append(s)

    results = []
    for s in cleaned[:80]:
        symbol = f"sh{s['code']}" if s['code'].startswith('6') else f"sz{s['code']}"
        kline_url = (f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
                     f"?symbol={symbol}&scale=240&ma=no&datalen=10")
        try:
            r = subprocess.run(
                ["curl", "-s", "--max-time", "8",
                 "-H", "User-Agent: Mozilla/5.0", kline_url],
                capture_output=True, text=True, timeout=12
            )
            klines = json.loads(r.stdout)
            if len(klines) < 6:
                continue
            up_days = 0
            for k in reversed(klines):
                if float(k["close"]) > float(k["open"]):
                    up_days += 1
                else:
                    break
            if up_days < 3:
                continue
            recent5 = klines[-5:]
            cum_chg = (float(recent5[-1]["close"]) - float(recent5[0]["open"])) / float(recent5[0]["open"]) * 100
            results.append({
                "code": s["code"], "name": s["name"],
                "today_chg": s["changepercent"],
                "up_days": up_days,
                "cum_chg": cum_chg,
                "turnover": s.get("turnoverratio", 0),
                "ltsz": s.get("nmc", 0) / 10000,
                "price": s["trade"]
            })
        except Exception:
            continue

    def score(x):
        sc = 0
        sc += x["up_days"] * 2
        sc += min(x["cum_chg"], 20)
        if 50 < x["ltsz"] < 200:
            sc += 3
        elif x["ltsz"] < 50:
            sc += 1
        if 3 < x["turnover"] < 15:
            sc += 2
        return sc

    # 评级逻辑（连涨池专属）
    def rating(x):
        if x["up_days"] >= 5 and x["cum_chg"] >= 20 and 50 < x["ltsz"] < 200:
            return "👀 优先观察", 4
        if x["up_days"] >= 4 and x["cum_chg"] >= 15:
            return "🟡 次选关注", 3
        if x["up_days"] >= 3:
            return "🟠 小仓博弈", 2
        return "⚪ 观望", 1

    for r in results:
        r["rating"], r["rating_priority"] = rating(r)

    # 先按评级优先级，再按分数
    results.sort(key=lambda x: (-x["rating_priority"], -score(x)))
    return results[:5]

# ============ 分类逻辑 ============
def is_chinext(code):
    """判断是否为非主板股票（创业板/科创板/北交所/ST）——全部剔除，只保留主板 60/00"""
    return code.startswith(("300", "301", "688", "689"))

def fmt_time(t):
    if not t: return "-"
    s = str(t).zfill(6)
    return f"{s[:2]}:{s[2:4]}:{s[4:]}"

def yi(v):
    return f"{v/1e8:.2f}"

def build_tiers(zt_pool):
    tiers = {
        "t34":         {"title": "🚀 三进四候选（当前 3 板）", "desc": "今日 3 板，明日冲击 4 板，决定行情高度的关键一战", "items": []},
        "multi":       {"title": "🏆 高位连板（≥4板）", "desc": "市场最高标，情绪标杆", "items": []},
        "second":      {"title": "二连板梯队（干净二板）", "desc": "昨日首板→今日二板，全天未炸，承接强", "items": []},
        "rebreak":     {"title": "⚡ 炸板回封（分歧转一致）", "desc": "盘中炸板后重新封回，多空分歧后多头重新掌控，常见于强势股洗盘", "items": []},
        "first":       {"title": "首板梯队（干净首板）", "desc": "今日新启动，全天未开板", "items": []},
    }
    for s in zt_pool:
        if is_chinext(s["c"]):
            continue   # 整个页面剔除创业板
        lbc = s.get("lbc", 1)
        zbc = s.get("zbc", 0)
        item = {
            "code": s["c"], "name": s["n"], "price": f"{s['p']/1000:.2f}",
            "zdp": f"{s['zdp']:.2f}", "lbc": lbc, "zbc": zbc,
            "fbt": fmt_time(s.get("fbt")), "hybk": s.get("hybk", ""),
            "fund": yi(s.get("fund", 0)), "hs": f"{s.get('hs',0):.1f}",
            "is_chinext": is_chinext(s["c"])
        }
        # 分类优先级：先看板高（梯队），再看走势（炸板回封）
        # 3板股票不管炸没炸过板，都归入"三进四候选"——明天核心任务是冲4板
        if lbc >= 4:
            tiers["multi"]["items"].append(item)     # 4板及以上
        elif lbc == 3:
            tiers["t34"]["items"].append(item)        # 三进四候选（含炸过板的）
        elif zbc >= 1:
            tiers["rebreak"]["items"].append(item)    # 炸板回封（仅2板及以下）
        elif lbc == 2:
            tiers["second"]["items"].append(item)     # 干净二板
        elif lbc == 1:
            tiers["first"]["items"].append(item)      # 干净首板
    return tiers

def build_sector_heatmap(zt_pool):
    """统计每个行业今日涨停家数（剔除创业板），找出热点板块"""
    heat = {}
    for s in zt_pool:
        if is_chinext(s["c"]):
            continue
        hy = s.get("hybk", "其他")
        heat[hy] = heat.get(hy, 0) + 1
    # 按热度排序
    return dict(sorted(heat.items(), key=lambda x: -x[1]))

def judge_mainline(zt_pool, zb_pool):
    """
    主线判断：4个维度打分
    - 广度（涨停家数）：30%
    - 梯队（最高连板）：30%
    - 封板坚决度：20%（1 - 炸板率）
    - 资金强度：20%（板块总封单对数）
    """
    # 按行业分组
    hy_zt = {}  # 涨停
    hy_zb = {}  # 炸板
    for s in zt_pool:
        if is_chinext(s["c"]):
            continue
        hy = s.get("hybk", "其他")
        hy_zt.setdefault(hy, []).append(s)
    for s in zb_pool:
        if is_chinext(s["c"]):
            continue
        hy = s.get("hybk", "其他")
        hy_zb.setdefault(hy, []).append(s)

    results = []
    for hy, stocks in hy_zt.items():
        # 1. 广度分（封顶8分）
        breadth = min(len(stocks), 8)

        # 2. 梯队分（最高连板）
        max_lbc = max(s.get("lbc", 1) for s in stocks)
        ladder = min(max_lbc, 5)

        # 3. 封板坚决度（1 - 炸板率）
        zb_count = len(hy_zb.get(hy, []))
        total = len(stocks) + zb_count
        zb_rate = zb_count / total if total else 0
        firmness = max(0, 1 - zb_rate)

        # 4. 资金强度（总封单，亿元）
        total_fund = sum(s.get("fund", 0) for s in stocks) / 1e8
        fund_score = min(3, math.log10(total_fund + 1))

        # 加权总分（10分制，四维各归一化）
        # 广度30% + 梯队30% + 封板坚决度20% + 资金强度20%
        score = (
            (breadth / 8 * 10) * 0.30 +
            (ladder / 5 * 10) * 0.30 +
            firmness * 10 * 0.20 +
            (fund_score / 3 * 10) * 0.20
        )

        if score >= 6:
            level = "🔥 主线"
        elif score >= 4:
            level = "🟡 支线"
        else:
            level = "⚪ 观察"

        results.append({
            "hy": hy,
            "score": round(score, 1),
            "level": level,
            "zt_count": len(stocks),
            "zb_count": zb_count,
            "max_lbc": max_lbc,
            "total_fund_yi": round(total_fund, 2),
            "top_stock": max(stocks, key=lambda s: s.get("lbc", 1)).get("n", ""),
        })

    results.sort(key=lambda x: -x["score"])
    return results

def pick_top5(zt_pool, etf_pool, sector_heat, concept_groups=None):
    """
    改进评分模型（全部基于真实数据）：
    - 板块热度：该行业今日涨停家数越多分越高（主线热点）
    - 概念热度：命中的集群概念越多分越高（跨主线加持）⭐新增
    - 资金强度：封单/流通市值比（抢购力度）
    - 首封时间：越早封板分越高（资金共识）
    - 连板趋势：zttj.days 历史连续涨停天数（趋势延续）
    - 换手健康：5%~25% 加分
    - 炸板次数：扣分
    """
    concept_groups = concept_groups or {}

    def get_concept_heat(code):
        """这只股票命中的所有集群概念的涨停数总和"""
        total = 0
        for concept, stocks in concept_groups.items():
            if any(s["c"] == code for s in stocks):
                total += len(stocks)
        return total

    def score(s):
        if is_chinext(s["c"]): return -999
        sc = 0
        hy = s.get("hybk", "")
        # 行业板块热度分
        sc += sector_heat.get(hy, 1) * 8
        # 概念热度分（跨主线加持，权重高）
        sc += get_concept_heat(s["c"]) * 0.3
        # 连板梯队分
        sc += (s.get("lbc", 1)) * 10
        # 资金强度：封单占流通市值比
        fund = s.get("fund", 0)
        ltsz = s.get("ltsz", 1)
        ratio = fund / ltsz if ltsz else 0
        sc += min(ratio * 100, 10)   # 最多加 10 分
        # 首封时间：9:30 前封板加分多
        fbt = s.get("fbt", 150000)
        if fbt <= 93000: sc += 5
        elif fbt <= 100000: sc += 3
        elif fbt <= 110000: sc += 1
        # 炸板扣分
        sc -= (s.get("zbc", 0)) * 4
        # 健康换手
        hs = s.get("hs", 0)
        if 5 < hs < 25: sc += 3
        return sc

    # 彻底过滤创业板
    pool_main = [s for s in zt_pool if not is_chinext(s["c"])]

    # 买入评级优先级（数值越大越靠前）
    # 龙头战法：首板拼速度 / 二板拼强度 / 三板拼人气
    rating_priority = {
        "👀 优先观察": 4,
        "🟡 次选关注": 3,
        "🟠 小仓博弈": 2,
        "⚪ 观望": 1,
    }

    # 先全量计算每只的买入评级和综合score，再按评级优先级+score排序
    def calc_rating(s):
        hy = s.get("hybk", "")
        heat = sector_heat.get(hy, 1)
        ratio = (s.get("fund", 0) / s.get("ltsz", 1) * 100) if s.get("ltsz") else 0
        lbc = s.get("lbc", 1)
        fbt = s.get("fbt", 150000)
        zbc = s.get("zbc", 0)

        # === 三板看辨识度（≥3板，人气龙头） ===
        if lbc >= 3:
            if heat >= 3 and zbc == 0:
                return "👀 优先观察"   # 三板+板块效应+不炸板 = 总龙候选
            elif heat >= 2:
                return "🟡 次选关注"
            else:
                return "🟠 小仓博弈"

        # === 二板看强度（2板，封单+封板质量） ===
        if lbc == 2:
            if ratio >= 2 and zbc == 0 and fbt <= 100000:
                return "👀 优先观察"   # 二板+封单强+早盘封板+不炸 = 真龙
            elif ratio >= 1 and zbc <= 1:
                return "🟡 次选关注"
            else:
                return "🟠 小仓博弈"

        # === 首板拼速度（1板，早盘+板块效应） ===
        if lbc == 1:
            if fbt <= 100000 and heat >= 3:
                return "🟡 次选关注"   # 首板早盘+板块热点 = 龙头候选
            elif fbt <= 110000:
                return "🟠 小仓博弈"
            else:
                return "⚪ 观望"

        return "⚪ 观望"

    for s in pool_main:
        s["_rating"] = calc_rating(s)
        s["_score"] = score(s)

    # 排序：评级优先级降序 → 综合score降序
    ranked = sorted(
        pool_main,
        key=lambda s: (rating_priority.get(s["_rating"], 0), s["_score"]),
        reverse=True
    )[:3]

    # 全市场最高板（用于"情绪联动"兜底提示）
    max_lbc_all = max((s.get("lbc", 1) for s in pool_main), default=1)
    market_leaders = [s for s in pool_main if s.get("lbc", 1) == max_lbc_all]

    stocks = []
    for s in ranked:
        hy = s.get("hybk", "")
        heat = sector_heat.get(hy, 1)
        fund_yi = s.get("fund", 0) / 1e8
        ltsz_yi = s.get("ltsz", 0) / 1e8
        ratio = (s.get("fund", 0) / s.get("ltsz", 1) * 100) if s.get("ltsz") else 0
        fbt = s.get("fbt", 0)
        fbt_str = fmt_time(fbt)
        days = (s.get("zttj") or {}).get("days", s.get("lbc", 1))
        lbc = s.get("lbc", 1)

        # ----- 明日买入评级（直接用前面算好的 _rating）-----
        buy_rating = s["_rating"]
        lbc_now = s.get("lbc", 1)
        if buy_rating == "👀 优先观察":
            if lbc_now >= 3:
                buy_reason = "三板辨识度龙头，板块效应强，总龙候选"
            else:
                buy_reason = "二板强度验证，封单坚决+早盘封板，真龙候选"
        elif buy_rating == "🟡 次选关注":
            if lbc_now == 1:
                buy_reason = "首板速度快+板块热点，龙头候选"
            else:
                buy_reason = "梯队地位明确，关注板块梯队能否续板"
        elif buy_rating == "🟠 小仓博弈":
            buy_reason = "独立行情，断板风险高，小仓试错"
        else:
            buy_reason = "尾盘封板，板块无加持，性价比低"

        # ----- 生成基于真实数据的推荐理由 -----
        reasons = []
        # 1. 明日买入建议（放在最前面）
        reasons.append(f"【明日操作】{buy_rating}：{buy_reason}")
        # 2. 梯队联动/情绪联动提醒
        if lbc == 2:
            # 先找同板块有没有更高板龙头
            same_sector_higher = [
                x for x in pool_main
                if x.get("hybk", "") == hy and x.get("lbc", 1) > 2 and x["c"] != s["c"]
            ]
            if same_sector_higher:
                # 同板块有龙头 → 看同板块
                sector_max_lbc = max(x.get("lbc", 1) for x in same_sector_higher)
                sector_leaders = [x for x in same_sector_higher if x.get("lbc", 1) == sector_max_lbc]
                leader_names = "、".join([f"{ld['n']}（{ld.get('lbc',3)}板）" for ld in sector_leaders[:2]])
                reasons.append(f"【梯队联动】2进3看同板块{sector_max_lbc}板龙头{leader_names}能否续板")
            elif market_leaders and max_lbc_all > 2:
                # 同板块没龙头 → 兜底看全市场最高板（情绪风向标）
                mkt_leader_names = "、".join([f"{ld['n']}（{ld.get('lbc',3)}板）" for ld in market_leaders[:2] if ld["c"] != s["c"]])
                if mkt_leader_names:
                    reasons.append(f"【情绪联动】板块无高标，联动参考市场龙头{mkt_leader_names}，分化断板时接力风险上升")
        # 3. 板块热度
        if heat >= 3:
            reasons.append(f"【板块】{hy}今日{heat}家涨停，属当前主线热点")
        elif heat == 2:
            reasons.append(f"【板块】{hy}今日{heat}家涨停，板块有联动效应")
        else:
            reasons.append(f"【板块】{hy}独立行情，{heat}家涨停")
        # 3.5 概念热度（跨主线加持）
        c_heat = get_concept_heat(s["c"])
        if c_heat >= 30:
            # 找出这只股票命中的概念名
            hit_concepts = [c for c, stocks in concept_groups.items()
                            if any(x["c"] == s["c"] for x in stocks)]
            top_concepts = "、".join(hit_concepts[:3])
            reasons.append(f"【概念】叠加{len(hit_concepts)}个集群概念（{top_concepts}），跨主线加持")
        elif c_heat >= 15:
            reasons.append(f"【概念】命中多概念集群，跨主线有支撑")
        # 4. 资金强度
        if ratio >= 2:
            reasons.append(f"【资金】封单{fund_yi:.1f}亿，占流通市值{ratio:.1f}%，抢购力度强")
        elif ratio >= 1:
            reasons.append(f"【资金】封单{fund_yi:.1f}亿，占流通市值{ratio:.1f}%，封单扎实")
        else:
            reasons.append(f"【资金】封单{fund_yi:.1f}亿")
        # 5. 首封时间
        if fbt <= 93000:
            reasons.append(f"【时间】{fbt_str}即封板，早盘资金共识强")
        elif fbt <= 103000:
            reasons.append(f"【时间】{fbt_str}封板，上午完成涨停")
        else:
            reasons.append(f"【时间】{fbt_str}封板")
        # 6. 趋势
        if lbc >= 3:
            reasons.append(f"【趋势】已{days}天{lbc}板，处于主升浪")
        elif lbc == 2:
            reasons.append(f"【趋势】二连板成功，趋势延续")
        else:
            reasons.append(f"【趋势】首板启动，待观察持续性")

        stocks.append({
            "name": s["n"], "code": s["c"], "hybk": hy,
            "lbc": lbc, "fund": f"{fund_yi:.2f}",
            "heat": heat, "ratio": f"{ratio:.2f}",
            "fbt": fbt_str, "days": days,
            "buy_rating": buy_rating,
            "reasons": reasons,
            "p": s.get("p", 0),
        })

    etf_ranked = sorted(etf_pool, key=lambda e: e.get("f6", 0), reverse=True)[:5]
    etfs = [{"name": e["f14"], "code": e["f12"], "chg": f"{e['f3']:.2f}", "amount": yi(e["f6"])} for e in etf_ranked]
    return stocks, etfs

def pick_first_board_top5(zt_pool, sector_heat):
    """
    从干净首板（lbc=1 且 zbc=0）中，预测"次日最可能进二板"的 Top5
    打分逻辑（基于打板圈公认的连板率规律）：
    """
    candidates = [s for s in zt_pool if s.get("lbc", 1) == 1 and s.get("zbc", 0) == 0 and not is_chinext(s["c"])]

    def score(s):
        sc = 0
        reasons = []
        # 1. 首封时间（最重要）
        fbt = s.get("fbt", 150000)
        if fbt <= 93500:
            sc += 5; reasons.append("早盘 9:35 前封板，资金抢筹坚决")
        elif fbt <= 100000:
            sc += 3; reasons.append("上午 10 点前封板，承接良好")
        elif fbt <= 110000:
            sc += 1; reasons.append("上午封板")
        else:
            reasons.append("午后封板，力度一般")
        # 2. 封单强度（占流通市值比）
        fund = s.get("fund", 0)
        ltsz = s.get("ltsz", 1)
        ratio = fund / ltsz * 100 if ltsz else 0
        if ratio >= 3:
            sc += 4; reasons.append(f"封单占流通市值 {ratio:.1f}%，锁仓意愿强")
        elif ratio >= 1.5:
            sc += 2; reasons.append(f"封单占流通市值 {ratio:.1f}%，封单扎实")
        else:
            reasons.append(f"封单占流通市值 {ratio:.1f}%，一般")
        # 3. 板块联动
        hy = s.get("hybk", "")
        heat = sector_heat.get(hy, 1)
        if heat >= 3:
            sc += 3; reasons.append(f"【板块】{hy}今日 {heat} 家涨停，主线热点，明天有接力")
        elif heat == 2:
            sc += 2; reasons.append(f"【板块】{hy}今日 {heat} 家涨停，有联动效应")
        else:
            reasons.append(f"【板块】{hy}孤板 {heat} 家，明日接力存疑")
        # 4. 流通市值（小盘弹性大）
        ltsz_yi = ltsz / 1e8
        if ltsz_yi < 50:
            sc += 3; reasons.append(f"流通市值 {ltsz_yi:.0f} 亿，小盘弹性大")
        elif ltsz_yi < 100:
            sc += 1; reasons.append(f"流通市值 {ltsz_yi:.0f} 亿")
        else:
            sc -= 2; reasons.append(f"流通市值 {ltsz_yi:.0f} 亿，偏大难连板")
        # 5. 换手健康度
        hs = s.get("hs", 0)
        if 5 <= hs <= 15:
            sc += 2; reasons.append(f"换手 {hs:.1f}%，健康充分")
        elif hs < 3:
            sc -= 1; reasons.append(f"换手仅 {hs:.1f}%，接近一字板，明日分歧风险")
        elif hs > 25:
            sc -= 1; reasons.append(f"换手 {hs:.1f}%，分歧过大")
        return sc, reasons, {
            "heat": heat, "ratio": ratio, "ltsz_yi": ltsz_yi, "hs": hs, "fbt": fbt
        }

    scored = []
    for s in candidates:
        sc, reasons, meta = score(s)
        scored.append((sc, s, reasons, meta))
    scored.sort(key=lambda x: -x[0])

    top5 = []
    for sc, s, reasons, meta in scored[:1]:
        # 评级
        if sc >= 10: grade = "A"; grade_color = "#16a34a"
        elif sc >= 6: grade = "B"; grade_color = "#f59e0b"
        else: grade = "C"; grade_color = "#8c95a5"
        top5.append({
            "name": s["n"], "code": s["c"], "hybk": s.get("hybk", ""),
            "grade": grade, "grade_color": grade_color,
            "fund": f"{s.get('fund',0)/1e8:.2f}",
            "fbt": fmt_time(meta["fbt"]),
            "reasons": reasons
        })
    return top5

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

def generate_html(date, zt_pool, zb_pool, etf_pool, picks=None):
    date_fmt = f"{date[:4]}-{date[4:6]}-{date[6:]}"
    weekday_cn = "一二三四五六日"[datetime.strptime(date, "%Y%m%d").weekday()]

    tiers = build_tiers(zt_pool)
    sector_heat = build_sector_heatmap(zt_pool)
    concept_groups = build_concept_groups(zt_pool)
    top5_stocks, top5_etfs = pick_top5(zt_pool, etf_pool, sector_heat, concept_groups)
    first_board_top5 = pick_first_board_top5(zt_pool, sector_heat)
    up5_pool = fetch_up5_pool()

    # 宽基指数 ETF
    broad_etf_list = fetch_broad_etf()
    broad_etf_html = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:0.6rem">'
    for e in broad_etf_list:
        color = "#e63946" if e["chg"] > 0 else ("#16a34a" if e["chg"] < 0 else "#666")
        broad_etf_html += f"""<div style="background:#f9fafb;border-radius:8px;padding:0.7rem 0.9rem">
          <div style="font-size:0.78rem;color:#666;margin-bottom:0.2rem">{e['name']}</div>
          <div style="font-size:1rem;font-weight:700;color:{color}">{e['chg']:+.2f}%</div>
          <div style="font-size:0.72rem;color:#9ca3af">¥{e['price']:.3f}</div>
        </div>"""
    broad_etf_html += "</div>"

    # 大盘指数（放在顶部）
    broad_index_list = fetch_broad_index()
    broad_index_html = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(140px,1fr));gap:0.6rem;margin-bottom:1.2rem">'
    for e in broad_index_list:
        color = "#e63946" if e["chg"] > 0 else ("#16a34a" if e["chg"] < 0 else "#666")
        broad_index_html += f"""<div style="background:linear-gradient(135deg,#fff5f5,#fff);border:1px solid #fee2e2;border-radius:8px;padding:0.6rem 0.9rem">
          <div style="font-size:0.75rem;color:#666;margin-bottom:0.15rem">{e['name']}</div>
          <div style="font-size:0.95rem;font-weight:700;color:{color}">{e['price']:.2f} <span style="font-size:0.8rem">{e['chg']:+.2f}%</span></div>
        </div>"""
    broad_index_html += "</div>"

    max_lbc = max((s.get("lbc", 1) for s in zt_pool if not is_chinext(s["c"])), default=1)
    cy_count = sum(1 for s in zt_pool if is_chinext(s["c"]))
    # 剔除创业板后的涨停数（用于统计卡片）
    zt_count_main = len([s for s in zt_pool if not is_chinext(s["c"])])

    # 首板晋级 Top5（预测次日进二板）——必须在梯队循环前生成
    first_board_cards = ""
    for i, s in enumerate(first_board_top5):
        reasons_html = "".join(f"<li>{r}</li>" for r in s["reasons"])
        first_board_cards += f"""<div class="stock-card first-board-card">
          <div class="stock-card-head">
            <div class="rank-badge" style="background:{s['grade_color']}">{s['grade']}</div>
            <div class="stock-meta">
              <div class="stock-name">{s['name']}</div>
              <div class="stock-code">{s['code']} · {s['hybk']}</div>
            </div>
            <div class="stock-tags">
              <span class="tag-lbc">首板</span>
              <span class="tag-fund">封单 {s['fund']}亿</span>
              <span class="tag-ratio">封板 {s['fbt']}</span>
            </div>
          </div>
          <ul class="stock-reasons">{reasons_html}</ul>
        </div>"""
    if not first_board_cards:
        first_board_cards = '<p class="muted">当日无符合条件的干净首板候选</p>'

    # 近5日连涨 Top5
    up5_cards = ""
    if up5_pool:
        for i, s in enumerate(up5_pool):
            # 生成理由
            reasons = []
            reasons.append(f"【连涨】连续 {s['up_days']} 天收阳，趋势明确")
            reasons.append(f"【涨幅】5日累计上涨 {s['cum_chg']:.1f}%，今日 +{s['today_chg']:.2f}%")
            if 50 < s['ltsz'] < 200:
                reasons.append(f"【市值】流通 {s['ltsz']:.0f} 亿，中等盘弹性好")
            elif s['ltsz'] < 50:
                reasons.append(f"【市值】流通 {s['ltsz']:.0f} 亿，小盘弹性大")
            else:
                reasons.append(f"【市值】流通 {s['ltsz']:.0f} 亿")
            if 3 < s['turnover'] < 15:
                reasons.append(f"【换手】{s['turnover']:.1f}%，量价配合健康")
            else:
                reasons.append(f"【换手】{s['turnover']:.1f}%")
            reasons_html = "".join(f"<li>{r}</li>" for r in reasons)
            up5_cards += f"""<div class="stock-card">
              <div class="stock-card-head">
                <div class="rank-badge" style="background:#0ea5e9">{i+1}</div>
                <div class="stock-meta">
                  <div class="stock-name">{s['name']}</div>
                  <div class="stock-code">{s['code']} · 现价 {s['price']}</div>
                </div>
                <div class="stock-tags">
                  <span class="tag-lbc" style="background:#0ea5e9">{s['up_days']}连阳</span>
                  <span class="tag-fund">5日+{s['cum_chg']:.1f}%</span>
                  <span class="tag-ratio">今日+{s['today_chg']:.2f}%</span>
                  <span class="tag-lbc">{s.get('rating', '⚪ 观望')}</span>
                </div>
              </div>
              <ul class="stock-reasons">{reasons_html}</ul>
            </div>"""
    else:
        up5_cards = '<p class="muted">当日无连续 5 日上涨的非涨停股</p>'

    # 梯队 HTML（只保留三进四）
    t34_html = ""
    if tiers.get("t34", {}).get("items"):
        t = tiers["t34"]
        t34_html = f"""<section class="tier-section" id="tier-t34">
          <h3>🚀 三进四梯队 <span class="count">{len(t['items'])}只</span></h3>
          <p class="tier-desc">{t['desc']}</p>
          {render_stock_table(t['items'])}
        </section>"""

    # 主线判断 HTML
    mainline_list = judge_mainline(zt_pool, zb_pool)
    mainline_html = '<div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:0.8rem">'
    for m in mainline_list[:6]:  # 只显示前6个
        bg = "#fff5f5" if "主线" in m["level"] else ("#fffbeb" if "支线" in m["level"] else "#f9fafb")
        border = "#e63946" if "主线" in m["level"] else ("#f59e0b" if "支线" in m["level"] else "#d1d5db")
        mainline_html += f"""<div style="background:{bg};border:1px solid {border};border-radius:10px;padding:0.9rem 1rem">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.4rem">
            <div style="font-size:1rem;font-weight:700">{m['hy']}</div>
            <div style="font-size:0.85rem;font-weight:700">{m['level']}</div>
          </div>
          <div style="font-size:1.6rem;font-weight:800;color:{border};margin-bottom:0.3rem">{m['score']}<span style="font-size:0.8rem;color:#666"> /10</span></div>
          <div style="font-size:0.78rem;color:#666;line-height:1.6">
            涨停 <b>{m['zt_count']}</b> 家 · 炸板 <b>{m['zb_count']}</b> 家<br>
            最高 <b>{m['max_lbc']}</b> 板 · 龙头 <b>{m['top_stock']}</b><br>
            总封单 <b>{m['total_fund_yi']}</b> 亿
          </div>
        </div>"""
    mainline_html += "</div>"

    # 概念板块分组 HTML（只显示有2只以上涨停的热门概念，最多5个）
    concept_html = ""
    if concept_groups:
        for concept, stocks in list(concept_groups.items())[:5]:
            stock_names = "、".join([f"{s['n']}({s['c']})" for s in stocks])
            concept_html += f"""<div class="concept-card">
              <div class="concept-name">{concept} <span class="concept-count">{len(stocks)}只涨停</span></div>
              <div class="concept-stocks">{stock_names}</div>
            </div>"""
    else:
        concept_html = '<p class="muted">当日无集群效应的热门概念</p>'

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

    # Top5 股票（卡片式布局，每张卡片一只股票）
    top5_stock_cards = ""
    for i, s in enumerate(top5_stocks):
        reasons_html = "".join(f"<li>{r}</li>" for r in s["reasons"])
        # 买入评级标签配色（A股习惯：红=涨=买入）
        rating = s.get("buy_rating", "")
        if "优先观察" in rating:
            rating_style = "background:#e63946;color:#fff"
        elif "次选" in rating:
            rating_style = "background:#f59e0b;color:#fff"
        elif "小仓" in rating:
            rating_style = "background:#f97316;color:#fff"
        else:
            rating_style = "background:#9ca3af;color:#fff"
        top5_stock_cards += f"""<div class="stock-card" style="{ 'border-left: 4px solid #e63946;' if '优先观察' in rating else '' }">
          <div class="stock-card-head">
            <div class="rank-badge">{i+1}</div>
            <div class="stock-meta">
              <div class="stock-name">{s['name']}</div>
              <div class="stock-code">{s['code']} · {s['hybk']}</div>
            </div>
            <div class="stock-tags">
              <span class="tag-lbc">{s['lbc']}板</span>
              <span class="tag-fund">封单 {s['fund']}亿</span>
              <span class="tag-ratio">占流通 {s['ratio']}%</span>
              <span style="{rating_style};font-size:0.75rem;padding:0.15rem 0.5rem;border-radius:4px;font-weight:600">{rating}</span>
            </div>
          </div>
          <ul class="stock-reasons">{reasons_html}</ul>
        </div>"""

    # Top5 ETF（横向小卡片）
    top5_etf_cards = ""
    for i, e in enumerate(top5_etfs):
        top5_etf_cards += f"""<div class="etf-card">
          <div class="etf-rank">#{i+1}</div>
          <div class="etf-name">{e['name']}</div>
          <div class="etf-code">{e['code']}</div>
          <div class="etf-chg up">+{e['chg']}%</div>
          <div class="etf-amt muted">{e['amount']}亿</div>
        </div>"""

    # 一进二回封数量（用于导航徽章）
    rebreak_count = len(tiers["rebreak"]["items"])
    t34_count = len(tiers["t34"]["items"])
    second_count = len(tiers["second"]["items"])
    multi_count = len(tiers["multi"]["items"])
    first_count = len(tiers["first"]["items"])

    # 主线板块（Top3 热点行业）
    hot_sectors_html = ""
    for hy, cnt in list(sector_heat.items())[:3]:
        color = "#e63946" if cnt >= 3 else "#f59e0b"
        hot_sectors_html += f'<span class="sector-chip" style="border-color:{color};color:{color}">{hy} × {cnt}</span>'

    return f"""<!-- Generated by Trae Work -->
<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>每日涨停复盘 · {date_fmt}</title>
<style>
:root {{
  --bg: #f5f7fa;
  --bg2: #ffffff;
  --ink: #1a1a2e;
  --muted: #8c95a5;
  --rule: #e8ecf1;
  --accent: #e63946;
  --accent-light: #ffe5e7;
  --accent2: #0ea5e9;
  --gold: #f59e0b;
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html {{ scroll-behavior: smooth; scroll-padding-top: 80px; }}
body {{ font-family: -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
       background: var(--bg); color: var(--ink); line-height: 1.6; padding: 0; }}
.container {{ max-width: 1200px; margin: 0 auto; padding: 1.5rem; }}

/* 顶部导航 */
.nav {{
  position: sticky; top: 0; z-index: 100;
  background: rgba(255,255,255,0.95); backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--rule);
  padding: 0.8rem 1.5rem;
}}
.nav-inner {{ max-width: 1200px; margin: 0 auto; display: flex; gap: 0.5rem; flex-wrap: wrap; align-items: center; }}
.nav-brand {{ font-weight: 800; font-size: 1.05rem; color: var(--accent); margin-right: 1.5rem; }}
.nav a {{
  font-size: 0.88rem; color: var(--ink); text-decoration: none;
  padding: 0.4rem 0.9rem; border-radius: 20px; transition: all 0.2s;
}}
.nav a:hover {{ background: var(--accent-light); color: var(--accent); }}
.nav a.active {{ background: var(--accent); color: #fff; font-weight: 600; }}
.nav a.active .num {{ background: #fff; color: var(--accent); }}
.nav a .num {{ background: var(--accent); color: #fff; font-size: 0.7rem; padding: 1px 6px; border-radius: 8px; margin-left: 0.3rem; }}

/* 头部 */
header {{ padding: 2rem 0 1.5rem; }}
header h1 {{ font-size: 2rem; font-weight: 800; letter-spacing: -0.02em; }}
header h1 .accent {{ color: var(--accent); }}
header .sub {{ color: var(--muted); margin-top: 0.5rem; font-size: 0.95rem; }}

/* 统计卡片 */
.stats {{
  display: grid; grid-template-columns: repeat(4, 1fr); gap: 0.8rem;
  margin: 1.5rem 0 2.5rem;
}}
.stat-card {{
  background: var(--bg2); border: 1px solid var(--rule); border-radius: 10px;
  padding: 1rem 1.2rem; position: relative; overflow: hidden;
  transition: transform 0.15s, box-shadow 0.15s;
  border-top: 3px solid var(--accent);
}}
.stat-card:hover {{ transform: translateY(-2px); box-shadow: 0 4px 12px rgba(0,0,0,0.06); }}
.stat-card .num {{
  font-size: 1.7rem; font-weight: 800; color: var(--accent);
  line-height: 1.1; text-align: left;
}}
.stat-card .label {{
  font-size: 0.8rem; color: var(--muted); margin-top: 0.3rem; text-align: left;
}}

/* 统计卡片每个有不同的顶部色条 */
.stat-card.c-red    {{ border-top-color: #e63946; }}
.stat-card.c-orange {{ border-top-color: #f59e0b; }}
.stat-card.c-gold   {{ border-top-color: #d97706; }}
.stat-card.c-green  {{ border-top-color: #16a34a; }}
.stat-card.c-gray   {{ border-top-color: #8c95a5; }}
.stat-card.c-red .num    {{ color: #e63946; }}
.stat-card.c-orange .num {{ color: #f59e0b; }}
.stat-card.c-gold .num   {{ color: #d97706; }}
.stat-card.c-green .num  {{ color: #16a34a; }}
.stat-card.c-gray .num   {{ color: #8c95a5; }}

/* 概念板块卡片 */
.concept-card {{
  background: var(--bg2); border: 1px solid var(--rule); border-radius: 10px;
  padding: 1rem 1.2rem; margin-bottom: 0.8rem;
  border-left: 3px solid var(--accent);
}}
.concept-name {{ font-weight: 700; font-size: 1rem; color: var(--ink); margin-bottom: 0.4rem; }}
.concept-count {{ font-size: 0.75rem; color: var(--accent); margin-left: 0.5rem; }}
.concept-stocks {{ font-size: 0.9rem; color: var(--muted); line-height: 1.6; }}

/* 区块 */
section.block {{
  background: var(--bg2); border: 1px solid var(--rule); border-radius: 14px;
  padding: 1.8rem; margin-bottom: 1.5rem;
}}
section.block > h2 {{
  font-size: 1.2rem; font-weight: 700; margin-bottom: 1.2rem;
  display: flex; align-items: center; gap: 0.6rem;
}}
section.block > h2::before {{
  content: ''; width: 4px; height: 1.2rem; background: var(--accent); border-radius: 2px;
}}
section.block > h2 .tag {{
  font-size: 0.72rem; background: var(--accent-light); color: var(--accent);
  padding: 2px 10px; border-radius: 10px; font-weight: 600;
}}

/* 梯队 */
.tier-section {{ margin-bottom: 2rem; }}
.tier-section:last-child {{ margin-bottom: 0; }}
.tier-section h3 {{
  font-size: 1.05rem; font-weight: 700; margin-bottom: 0.3rem;
  display: flex; align-items: center; gap: 0.5rem;
}}
.tier-section h3 .count {{
  font-size: 0.75rem; background: var(--bg); color: var(--muted);
  padding: 2px 8px; border-radius: 10px; font-weight: 500;
}}
.tier-section.highlight h3 {{ color: var(--gold); }}
.tier-section.highlight h3 .count {{ background: #fef3c7; color: var(--gold); }}
.tier-desc {{ font-size: 0.85rem; color: var(--muted); margin-bottom: 0.8rem; }}

/* 表格 */
.table-wrap {{ overflow-x: auto; overflow-y: auto; max-height: 600px; border-radius: 8px; border: 1px solid var(--rule); }}
table {{ width: 100%; border-collapse: collapse; font-size: 0.88rem; }}
thead {{ background: var(--bg); position: sticky; top: 0; }}
th, td {{ padding: 0.7rem 0.9rem; text-align: left; border-bottom: 1px solid var(--rule); }}
th {{ font-weight: 600; color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.05em; }}
tbody tr:hover {{ background: #fafbfc; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.up {{ color: var(--accent); font-weight: 600; }}
.muted {{ color: var(--muted); font-size: 0.8rem; }}

/* 徽标 */
.badge {{
  display: inline-block; font-size: 0.7rem; padding: 2px 7px;
  border-radius: 10px; margin-left: 0.3rem; font-weight: 600;
}}
.badge-cy {{ background: #dcfce7; color: #16a34a; }}
.badge-zb {{ background: #fef3c7; color: #d97706; }}
.badge-lbc {{ background: var(--accent); color: #fff; }}

/* Top5 子标题 */
.sub-title {{ font-size: 1rem; font-weight: 700; color: var(--ink); margin-bottom: 1rem; }}

/* 股票卡片列表 */
.stock-list {{ display: flex; flex-direction: column; gap: 0.6rem; }}
.stock-card {{
  border: 1px solid var(--rule); border-radius: 8px; padding: 0.7rem 1rem;
  background: #fafbfc; transition: all 0.15s;
}}
.stock-card:hover {{ border-color: var(--accent); background: #fff; }}
.stock-card-head {{
  display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap;
}}
.rank-badge {{
  width: 1.6rem; height: 1.6rem; border-radius: 50%;
  background: var(--gold); color: #fff; font-weight: 800;
  display: flex; align-items: center; justify-content: center; font-size: 0.85rem;
  flex-shrink: 0;
}}
.stock-meta {{ flex: 1; min-width: 120px; }}
.stock-name {{ font-size: 0.95rem; font-weight: 700; color: var(--ink); }}
.stock-code {{ font-size: 0.72rem; color: var(--muted); margin-top: 0.1rem; }}
.stock-tags {{ display: flex; gap: 0.5rem; flex-wrap: wrap; }}
.stock-tags span {{
  font-size: 0.78rem; padding: 3px 10px; border-radius: 12px; font-weight: 600;
}}
.tag-lbc {{ background: var(--accent); color: #fff; }}
.tag-fund {{ background: #e0f2fe; color: #0369a1; }}
.tag-ratio {{ background: #fef3c7; color: #b45309; }}
.stock-reasons {{
  list-style: none; padding: 0; margin-top: 0.5rem;
  display: grid; grid-template-columns: repeat(3, 1fr);
  gap: 0.2rem 1rem;
}}
.stock-reasons li {{
  font-size: 0.85rem; color: #333; line-height: 1.5;
  padding-left: 1rem; position: relative;
}}
.stock-reasons li::before {{
  content: '▸'; position: absolute; left: 0; color: var(--accent); font-weight: bold;
}}

/* ETF 横向卡片 */
.etf-list {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 0.8rem; }}
.etf-card {{
  background: #fafbfc; border: 1px solid var(--rule); border-radius: 10px;
  padding: 1rem; text-align: center; transition: all 0.15s;
}}
.etf-card:hover {{ border-color: var(--accent2); transform: translateY(-2px); }}
.etf-rank {{ font-size: 0.8rem; color: var(--muted); font-weight: 600; }}
.etf-name {{ font-size: 0.92rem; font-weight: 700; margin: 0.4rem 0; line-height: 1.3; }}
.etf-code {{ font-size: 0.75rem; color: var(--muted); }}
.etf-chg {{ font-size: 1.1rem; font-weight: 800; margin: 0.5rem 0 0.2rem; }}
.etf-amt {{ font-size: 0.75rem; }}

/* 首板晋级推荐区块 */
.first-board-recommend {{
  background: linear-gradient(135deg, #f0fdf4 0%, #fefce8 100%);
  border: 1px solid #bbf7d0; border-radius: 12px;
  padding: 1.2rem; margin-bottom: 1.2rem;
}}
.first-board-recommend h4 {{
  font-size: 1rem; font-weight: 700; color: #15803d; margin-bottom: 0.3rem;
}}
.first-board-card {{ background: #fff !important; }}

/* 主线板块 chips */
.sector-bar {{ display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 1.2rem; padding: 0.8rem 1rem; background: var(--bg); border-radius: 8px; }}
.sector-bar .label {{ font-size: 0.82rem; color: var(--muted); margin-right: 0.5rem; align-self: center; }}
.sector-chip {{
  font-size: 0.82rem; font-weight: 600; padding: 3px 10px;
  border: 1.5px solid; border-radius: 14px; background: #fff;
}}

/* 免责声明 */
footer {{
  margin-top: 3rem; padding: 1.5rem 0; border-top: 1px solid var(--rule);
  font-size: 0.8rem; color: var(--muted); text-align: center;
}}

/* 响应式 */
@media (max-width: 768px) {{
  .stats {{ grid-template-columns: repeat(2, 1fr); }}
  .etf-list {{ grid-template-columns: repeat(2, 1fr); }}
  .stock-reasons {{ grid-template-columns: 1fr; }}
  .nav-inner {{ gap: 0.3rem; }}
  .nav a {{ padding: 0.3rem 0.6rem; font-size: 0.82rem; }}
  .stock-card-head {{ flex-direction: column; align-items: flex-start; }}
}}</style>
</head>
<body>

<nav class="nav">
  <div class="nav-inner">
    <div class="nav-brand">📈 涨停复盘</div>
    <a href="#top5">⭐ TOP3</a>
    <a href="#tier-t34">🚀 三进四<span class="num">{t34_count}</span></a>
    <a href="#up5">📈 连涨精选</a>
  </div>
</nav>

<div class="container">
  <header>
    <h1>每日涨停复盘 · <span class="accent">{date_fmt}</span></h1>
  </header>

  {broad_index_html}

  <section class="block" id="top5">
    <h2>⭐ 精选关注 TOP3 <span class="tag">已剔除创业板</span></h2>
    <div class="sector-bar">
      <span class="label">🔥 今日热点板块 TOP3：</span>
      {hot_sectors_html}
    </div>

    <h3 class="sub-title">📊 个股精选（基于板块热度 + 资金强度 + 趋势综合评分）</h3>
    <div class="stock-list">
      {top5_stock_cards}
    </div>

    <div class="first-board-recommend">
      <h4>🎯 首板晋级 TOP1（预测明日进二板概率评级）</h4>
      <p class="muted" style="margin-bottom:1rem;">基于封板时间、封单强度、板块联动、流通市值、换手健康度综合评分，已剔除创业板</p>
      <div class="stock-list">{first_board_cards}</div>
    </div>
  </section>

  {t34_html}

  <section class="block" id="mainline">
    <h2>🎯 主线判断 <span class="tag">4维评分</span></h2>
    <p class="muted" style="margin-bottom:1rem;">广度30% + 梯队30% + 封板坚决度20% + 资金强度20% · 🔥主线≥6分 · 🟡支线4~6分 · ⚪观察<4分</p>
    {mainline_html}
  </section>

  {render_tracking_section(picks or {}, date)}

  <section class="block" id="up5">
    <h2>📈 近 5 日连涨精选 <span class="tag">非涨停 · 可关注</span></h2>
    <p class="muted" style="margin-bottom:1rem;">连续 3+ 天收阳但今日未涨停，趋势延续型个股，已剔除创业板/科创板/ST</p>
    <div class="stock-list">
      {up5_cards}
    </div>
  </section>

  <footer>
    <p>⚠️ 本页面仅作数据整理，不构成任何投资建议。股市有风险，入市需谨慎。</p>
    <p style="margin-top:0.3rem;">数据源：东方财富 / 新浪财经 · 自动生成于 {datetime.now().strftime("%Y-%m-%d %H:%M")}</p>
  </footer>
</div>

<script>
// 滚动监听：滚到哪个区块，对应导航按钮高亮
const navLinks = document.querySelectorAll('.nav a[href^="#"]');
const sections = [];
navLinks.forEach(link => {{
  const id = link.getAttribute('href').slice(1);
  const el = document.getElementById(id);
  if (el) sections.push({{ el: el, link: link }});
}});

function onScroll() {{
  const scrollPos = window.scrollY + 120; // 导航栏高度偏移
  let current = null;
  sections.forEach(s => {{
    if (s.el.offsetTop <= scrollPos) current = s;
  }});
  navLinks.forEach(l => l.classList.remove('active'));
  if (current) current.link.classList.add('active');
}}
window.addEventListener('scroll', onScroll, {{ passive: true }});
onScroll(); // 初始化
</script>
</body>
</html>"""

# ============ 推荐追踪（picks.json） ============
PICKS_FILE = "picks.json"
TRACK_DAYS = 7  # 核心股追踪保留的最近交易日数

def load_picks():
    """读取历史推荐记录"""
    try:
        with open(PICKS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def save_picks(picks):
    """保存推荐记录"""
    with open(PICKS_FILE, "w", encoding="utf-8") as f:
        json.dump(picks, f, ensure_ascii=False, indent=2)

def fetch_kline(code, datalen=10):
    """拉日K线（新浪），返回 list[{day, open, close, high, low}]"""
    prefix = "sh" if code.startswith(("6", "9")) else "sz"
    url = (f"https://quotes.sina.cn/cn/api/json_v2.php/CN_MarketDataService.getKLineData"
           f"?symbol={prefix}{code}&scale=240&ma=no&datalen={datalen}")
    try:
        r = subprocess.run(
            ["curl", "-s", "--max-time", "10",
             "-H", "User-Agent: Mozilla/5.0", url],
            capture_output=True, text=True, timeout=15
        )
        return json.loads(r.stdout)
    except Exception:
        return []

def update_picks_with_next_day(picks, current_date):
    """
    对历史推荐（不含今天），回填「推荐日后第1~5天」的表现。
    picks 结构：
      {
        "20261207": [
          {"code":"600xxx","name":"xxx","rec_close":14.37,
           "d1":{"date":"20261208","close":15.81,"chg":10.02,"is_zt":true},
           ...
           "d5":{"date":"20261212","close":...,"chg":...,"is_zt":false}},
          ...
        ],
        ...
      }
    """
    for date, stocks in picks.items():
        if date >= current_date:
            continue
        for s in stocks:
            klines = fetch_kline(s["code"], datalen=20)
            rec_day_fmt = f"{date[:4]}-{date[4:6]}-{date[6:]}"
            post_klines = []
            found_rec = False
            for k in klines:
                if found_rec:
                    post_klines.append(k)
                    if len(post_klines) >= 5:
                        break
                if k["day"] == rec_day_fmt:
                    found_rec = True

            try:
                rec_close = float(s["rec_close"])
                prev_close = rec_close  # 第一天相对推荐日，之后相对前一天
                for i, k in enumerate(post_klines, 1):
                    key = f"d{i}"
                    if s.get(key) and s[key].get("date") == k["day"].replace("-", ""):
                        # 已回填的也要更新 prev_close
                        prev_close = float(s[key]["close"])
                        continue
                    close = float(k["close"])
                    chg = (close - prev_close) / prev_close * 100       # 当天盈亏
                    cum_chg = (close - rec_close) / rec_close * 100      # 相对推荐价累计
                    s[key] = {
                        "date": k["day"].replace("-", ""),
                        "close": round(close, 2),
                        "chg": round(chg, 2),
                        "cum_chg": round(cum_chg, 2),
                        "is_zt": chg >= 9.5,
                        "is_red": chg > 0,
                    }
                    prev_close = close
            except Exception:
                pass
    return picks

def save_today_picks(picks, date, top5_stocks):
    """只保存「👀 优先观察」评级的核心股。去除已推荐过的重复股票。picks 只保留最近 5 天。"""
    # 收集历史已推荐过的 code（不含今天）
    recommended_codes = set()
    for d, stocks in picks.items():
        if d >= date:
            continue
        for s in stocks:
            recommended_codes.add(s["code"])

    core = [s for s in top5_stocks if "优先观察" in s.get("buy_rating", "")]
    picks[date] = []
    for s in core:
        # 去重：这只票之前推荐过，就不再记录
        if s["code"] in recommended_codes:
            continue
        recommended_codes.add(s["code"])  # 同一天内也去重
        picks[date].append({
            "code": s["code"],
            "name": s["name"],
            "rec_close": s.get("p", 0) / 1000 if s.get("p") else None,
            "d1": None, "d2": None, "d3": None, "d4": None, "d5": None,
        })

    # 只保留最近 7 个交易日
    all_dates = sorted(picks.keys(), reverse=True)
    keep = set(all_dates[:TRACK_DAYS])
    picks = {d: picks[d] for d in picks if d in keep}
    return picks

def render_tracking_section(picks, current_date):
    """渲染「核心股追踪」板块：只显示优先观察股，最近 7 个交易日推荐 + 连续 5 天表现"""
    dates = sorted([d for d in picks.keys() if d <= current_date], reverse=True)[:TRACK_DAYS]

    rows_html = ""
    stats = {i: {"red": 0, "zt": 0, "eval": 0} for i in range(1, 6)}

    def cell(d):
        if d is None:
            return '<span style="color:#9ca3af">—</span>'
        chg = d["chg"]
        # 从 d 的 date 字段取出 MM-DD
        d_date = d.get("date", "")
        short = f"{d_date[4:6]}-{d_date[6:]}" if len(d_date) == 8 else ""
        if d.get("is_zt"):
            return f'<span style="color:#e63946;font-weight:700">{short} 🔴{chg:+.2f}%</span>'
        elif d.get("is_red"):
            return f'<span style="color:#e63946">{short} 🔴{chg:+.2f}%</span>'
        else:
            return f'<span style="color:#16a34a">{short} 🟢{chg:+.2f}%</span>'

    for d in reversed(dates):
        stocks = picks[d]
        for s in stocks:
            # 找最近一天有数据的收盘价（D1-D5 中最后一个非空的）
            latest_cum = None
            for i in range(1, 6):
                di = s.get(f"d{i}")
                if di:
                    stats[i]["eval"] += 1
                    if di.get("is_zt"): stats[i]["zt"] += 1
                    if di.get("is_red"): stats[i]["red"] += 1
                    latest_cum = di.get("cum_chg", di.get("chg"))

            # 行尾列：5天累计涨幅（相对推荐价）
            if latest_cum is None:
                total_summary = '<span style="color:#9ca3af">—</span>'
            else:
                color = "#e63946" if latest_cum > 0 else "#16a34a"
                total_summary = f'<span style="color:{color};font-weight:700">{latest_cum:+.2f}%</span>'

            # 新增列：D1收盘价买入后的持仓收益（D2~D5 最新收盘价 / D1收盘价 - 1）
            d1 = s.get("d1")
            if d1 and d1.get("close"):
                buy = d1["close"]
                sell = None
                for i in range(2, 6):
                    di = s.get(f"d{i}")
                    if di and di.get("close"):
                        sell = di["close"]
                if sell is None:
                    d1_summary = '<span style="color:#9ca3af">—</span>'
                else:
                    ret = (sell - buy) / buy * 100
                    c = "#e63946" if ret > 0 else ("#16a34a" if ret < 0 else "#666")
                    d1_summary = f'<span style="color:{c};font-weight:700">{ret:+.2f}%</span>'
            else:
                d1_summary = '<span style="color:#9ca3af">—</span>'

            rows_html += f"""<tr>
              <td style="font-size:0.85rem;text-align:center">{d[:4]}-{d[4:6]}-{d[6:]}</td>
              <td style="font-size:0.85rem;font-weight:600;text-align:center">{s['name']}</td>
              <td style="font-size:0.85rem;text-align:center">{cell(s.get('d1'))}</td>
              <td style="font-size:0.85rem;text-align:center">{cell(s.get('d2'))}</td>
              <td style="font-size:0.85rem;text-align:center">{cell(s.get('d3'))}</td>
              <td style="font-size:0.85rem;text-align:center">{cell(s.get('d4'))}</td>
              <td style="font-size:0.85rem;text-align:center">{cell(s.get('d5'))}</td>
              <td style="font-size:0.85rem;font-weight:600;text-align:center">{total_summary}</td>
              <td style="font-size:0.85rem;text-align:center;background:#fffbeb">{d1_summary}</td>
            </tr>"""

    # 统计区：每天的收红率
    def rate(red, eval_):
        return f"{red/eval_*100:.0f}%" if eval_ > 0 else "—"

    stats_items = "".join(
        f'<div>D{i} 收红：<b style="color:#e63946">{rate(stats[i]["red"], stats[i]["eval"])}</b>'
        f'（{stats[i]["red"]}/{stats[i]["eval"]}）</div>'
        for i in range(1, 6)
    )
    stats_html = f"""<div style="display:flex;gap:1.2rem;margin:0.8rem 0;font-size:0.85rem;flex-wrap:wrap">
      {stats_items}
    </div>"""

    # 总体胜率：基于「次日收盘价买入」口径
    # 买入价 = D1 收盘价；收益 = 最新可用日（D2~D5）相对 D1 收盘价的累计涨幅
    all_cum = []
    all_stocks = 0
    win_zt = 0  # 持仓期间涨停次数
    for d in reversed(dates):
        for s in picks[d]:
            all_stocks += 1
            d1 = s.get("d1")
            if not d1:
                continue  # D1 还没数据（今天刚推荐）
            buy_close = d1.get("close")
            if not buy_close:
                continue
            # 找 D2~D5 中最新一个有数据的
            latest = None
            for i in range(2, 6):
                di = s.get(f"d{i}")
                if di and di.get("close"):
                    latest = di
                    if di.get("is_zt"):
                        win_zt += 1
            if latest is None:
                continue  # 只有 D1 一天，还没持仓收益数据
            cum = (latest["close"] - buy_close) / buy_close * 100
            all_cum.append(cum)

    win_count = sum(1 for c in all_cum if c > 0)
    win_rate = win_count / len(all_cum) * 100 if all_cum else 0
    avg_chg = sum(all_cum) / len(all_cum) if all_cum else 0
    win_color = "#e63946" if win_rate >= 50 else "#16a34a"
    overall_html = f"""<div style="margin-top:1rem;padding:0.8rem 1rem;background:linear-gradient(135deg,#fef3c7,#fff);border-radius:8px;font-size:0.85rem;display:flex;gap:1.5rem;flex-wrap:wrap">
      <div>📊 总体胜率：<b style="color:{win_color}">{win_rate:.0f}%</b>（{win_count}/{len(all_cum)}）</div>
      <div>📈 平均收益：<b style="color:{'#e63946' if avg_chg > 0 else '#16a34a'}">{avg_chg:+.2f}%</b></div>
      <div>🎯 推荐总数：<b>{all_stocks}</b> 只（含待验证）</div>
      <div>🚀 持仓涨停：<b>{win_zt}</b> 次</div>
      <div style="color:#9ca3af;font-size:0.78rem">口径：D1 收盘价买入，统计 D2 起的持仓收益</div>
    </div>"""

    return f"""
  <section class="block" id="tracking">
    <div class="block-title" style="display:flex;align-items:center;gap:0.5rem">
      <span>🎯 核心股追踪</span>
      <span style="font-size:0.75rem;color:#9ca3af;font-weight:400">仅「优先观察」· 已去重 · 最近7个交易日 · 连续5天表现</span>
    </div>
    {stats_html}
    <div style="overflow-x:auto">
      <table style="width:100%;border-collapse:collapse;font-size:0.85rem">
        <thead>
          <tr style="border-bottom:2px solid #e5e7eb">
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">推荐日</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">股票</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">D1</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">D2</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">D3</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">D4</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">D5</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#666">累计</th>
            <th style="text-align:center;padding:0.4rem 0.6rem;font-size:0.8rem;color:#b45309;background:#fffbeb">次日买入收益</th>
          </tr>
        </thead>
        <tbody>{rows_html}</tbody>
      </table>
    </div>
    {overall_html}
  </section>"""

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

    # 推荐追踪：读历史 → 回填次日表现 → 写入今日推荐
    picks = load_picks()
    print(f"  历史推荐: {len(picks)} 天")
    picks = update_picks_with_next_day(picks, date)

    # 先写入今日 Top5，再渲染，保证「核心股追踪」当天就能看到今日推荐
    sector_heat = build_sector_heatmap(zt_pool)
    concept_groups = build_concept_groups(zt_pool)
    top5_stocks, _ = pick_top5(zt_pool, etf_pool, sector_heat, concept_groups)
    picks = save_today_picks(picks, date, top5_stocks)
    save_picks(picks)
    print(f"  今日 Top5 已写入 picks.json")

    html = generate_html(date, zt_pool, zb_pool, etf_pool, picks=picks)

    with open("index.html", "w", encoding="utf-8") as f:
        f.write(html)
    print(f"✅ 已生成 index.html ({len(html)} 字节)")

if __name__ == "__main__":
    main()
