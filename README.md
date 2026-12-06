# 每日涨停复盘（自动版）

每个交易日 15:35（A股收盘后）自动拉取数据，生成涨停复盘网页。

## 工作流程

1. **15:35**（北京时间）GitHub Actions 自动触发
2. 运行 `generate.py`，拉取东方财富涨停池/炸板池 + 新浪 ETF 涨幅榜
3. 自动分类：高位连板 / 二连板 / 一进二回封 / 首板
4. 筛选 TOP5（已剔除创业板 300/301）+ ETF TOP5
5. 生成 `index.html` 并发布到 GitHub Pages

## 固定网址

启用 Pages 后：
```
https://shenwei4282-collab.github.io/limit-up-daily/
```

每天打开这个网址，就是当天最新的复盘。

## 数据源

- 涨停池/炸板池：东方财富公开接口 `push2ex.eastmoney.com`
- ETF 涨幅榜：新浪财经公开接口
- 全部免费、无需登录、无密钥

## 手动生成

```bash
python3 generate.py          # 用今天日期
python3 generate.py 20261204 # 指定日期
```

会在当前目录生成 `index.html`，双击即可打开。

## ⚠️ 免责声明

本项目仅作数据整理，不构成任何投资建议。
