import openpyxl, sys, io, json
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

wb = openpyxl.load_workbook(r'D:\AI_\TradingAgents-CN-main\tradingcc\FinGAIA_%E5%85%AC%E5%BC%80%E9%A2%98%E7%9B%AE.xlsx')
ws = wb.active

all_items = []
for row in range(2, ws.max_row+1):
    f = ws.cell(row, 6).value
    all_items.append({
        'id': ws.cell(row, 1).value,
        'industry': ws.cell(row, 2).value,
        'difficulty': ws.cell(row, 3).value,
        'question': ws.cell(row, 4).value or '',
        'answer': str(ws.cell(row, 5).value or '')[:100],
        'file': str(f).strip() if f else '无'
    })

# TradingCC 现有能力:
# A: akshare获取A股/港股/期货行情 + Python计算
# B: Yahoo Finance获取美股数据
# C: 技术指标计算(MACD/RSI/KDJ/Boll/MA)
# D: 基本面数据(财务报表/估值)
# E: 新闻/情绪数据
# F: bash执行Python(scipy/numpy/pandas/statsmodels)
# G: LLM内置知识(法规/常识/金融理论)
# H: bash+curl有限网页访问

# 不适配标记:
# X0: 有附件(图片/音频/视频/文档)
# X3: 需要视频理解
# X4: 需要PDF/DOCX解析
# X5: 需要特定网站深度浏览
# X6: 需要非金融数据源
# X7: 需要特定排行榜/龙虎榜

rules = {
    1: ('X5', '国家开发银行官网特定新闻+赛迪顾问预测'),
    2: ('X5', '五粮液半年报股东大会投资者参与比例(需读PDF报告)'),
    3: ('X5', '高铁上市公司业绩预告(需搜索+聚合)'),
    4: ('X7', '中商情报网排行榜+年报每股收益'),
    5: ('X5', '蔚来相关公司ESG报告(需确定公司+读报告)'),
    6: ('X5', '东吴期货董事长变更历史(需查工商信息)'),
    7: ('X5', '外汇远期掉期桥机构名单(需查特定文件)'),
    8: ('X5', '中国外汇中心同业拆借月报'),
    9: ('G', '期货交易规则文件识别，LLM知识可判断'),
    10: ('X5', '银保监会处罚文件细节'),
    11: ('X5', 'Yahoo Finance特定文章(Tax brackets)'),
    12: ('X5', 'Yahoo Finance Insurance文章'),
    13: ('X5', 'Yahoo Finance Personal Loans文章'),
    16: ('H', '比特币收盘价(英为财经需curl)'),
    17: ('H', '汇率转换链(中国货币网需curl)'),
    18: ('X5', '紫金信托官网年报'),
    19: ('X6', 'Reuters官网特定新闻'),
    20: ('F', 'Altman Z-score纯公式计算'),
    21: ('X7', '东方财富龙虎榜+公司成立时间'),
    22: ('X5', '天天基金网特定筛选条件'),
    23: ('X5', '英为财经含杠杆自由现金流'),
    24: ('X5', '英为财经A股基本面数据'),
    25: ('X5', '平安保险官网疾病条款'),
    33: ('X5', '银保监会处罚信息公开表'),
    34: ('X5', '证监会处罚案件细节'),
    35: ('X5', '外汇局通报细节'),
    37: ('X7', '东方财富龙虎榜特定日期筛选'),
    41: ('G', '社会保险法条款，LLM知识'),
    42: ('X5', '中国银行官网特定文件'),
    43: ('G', '维基百科交割词条违约交割条款'),
    44: ('X5', '金融监管总局陕西保险数据'),
    45: ('X5', '央行官网公积金利率通知'),
    46: ('B', 'AAPL股票交易量，Yahoo Finance'),
    47: ('X5', '上期所月度统计数据(需浏览网站)'),
    48: ('G', '大英百科全书期货市场，LLM知识'),
    49: ('G', '反洗钱法临时冻结时限，LLM知识'),
    52: ('X5', '天天基金网持仓+基本面交叉查询'),
    53: ('B', 'BA历史数据+AAPL涨跌幅，Yahoo Finance'),
    54: ('G', '期货和衍生品法维基百科，LLM知识'),
    55: ('D', 'A股基本每股收益对比，基本面工具'),
    61: ('X5', '中国银行信息披露报告'),
    62: ('X5', '中国银行博士后招收公告'),
    63: ('A', '上期所锌交割数据，akshare可获取'),
    66: ('X5', '东方财富研报内容'),
    69: ('A+C', 'A股日K+均线金叉计算'),
    70: ('G', '债券市场发行环比变化(需精确数据，LLM可能不准)'),
    71: ('X5', '商业银行资本管理办法新旧对比'),
    72: ('X5', '花旗银行年报+引用文件'),
    73: ('X5', '招商银行ESG报告图片内容'),
    74: ('X5', '平安银行董事会决议'),
    75: ('A', '股指期货成交量数据，akshare可获取'),
    77: ('A+F', 'A股收盘价+ADF+ACF/PACF分析'),
    78: ('X5', '郑商所交割仓库名录'),
    79: ('X5', '农行ESG报告图片内容'),
    81: ('D', '000001年报数据验证，基本面工具'),
    82: ('X5', 'gov.cn通知章节计数'),
    83: ('X5', '外汇管理局通知附件'),
    84: ('X6', '央视网新闻联播主持人'),
    85: ('X5', '上交所上市审核公告'),
    86: ('X5', '深交所公告查询统计'),
    90: ('X5', '特定房贷计算器网站交互'),
    91: ('F', '置换密码编程，纯算法'),
    92: ('X6', 'YouTube视频内容'),
    93: ('X5', '基金业协会报告图片数据'),
    95: ('X6', '维基百科历史版本'),
    96: ('X7', '同花顺龙虎榜'),
    98: ('X5', '中行汇率+摩斯编码'),
    100: ('X6', '维基百科历史版本对比'),
    101: ('X5', '上交所基金数据'),
    102: ('X5', '上交所基金数据'),
    110: ('X5', '深交所股票总股本排名'),
    120: ('X6', 'TikTok标志颜色+基金信息'),
    122: ('X5', '统计局信贷数据+汇率'),
    123: ('A', '国债期货数据+持仓排名，akshare可获取'),
    124: ('F', 'LPR数据ADF检验(数据需从网页获取或LLM已知)'),
    125: ('X6', '央视财经栏目+期货持仓量'),
    126: ('G', '期货公司监督管理办法罚款条文计数'),
    127: ('F', '牛顿法优化，纯数值计算'),
    128: ('D+F', '银行基本面数据+排名计算'),
    130: ('X5', '保险协会word文件'),
    131: ('X5+X6', '保险术语+维基百科历史'),
    132: ('X5', '东方财富财经早餐文章计数'),
    133: ('X6', '央视正点财经记者'),
    139: ('A', 'A股跌停天数统计，akshare日K数据'),
    142: ('A+F', 'A股历史股价计算(不复权)'),
    144: ('A+F', '基金涨幅排名+持仓贡献计算'),
    145: ('X6', '维基百科差价合同历史版本'),
    146: ('X5', '特定房贷计算器网站'),
    147: ('X7', '同花顺龙虎榜'),
    161: ('A', '基金净值数据，akshare可获取'),
    165: ('A+F', 'akshare获取指数+最大回撤计算'),
    167: ('A+F', 'akshare获取茅台+MACD/KDJ计算'),
    170: ('F', '债券收益率数值计算'),
    172: ('F', '债券久期公式计算'),
    173: ('A+F', 'akshare获取PX2406+标准差'),
    175: ('X7', '东方财富龙虎榜+RSI信号'),
    182: ('X7+F', '东方财富龙虎榜+夏普比率'),
    183: ('X7+F', '东方财富板块涨幅+AO指标'),
    185: ('X7+F', '东方财富龙虎榜+WPR指标'),
    186: ('X4', '需解析PDF研报'),
    187: ('X4', '需解析PDF研报'),
    188: ('X4', '需解析PDF研报'),
    191: ('X3', '需视频理解'),
    192: ('A+F', '股票+shibor+夏普比率计算'),
    194: ('A+F', '期货数据+ARIMA拟合+预测'),
    195: ('A+F', '期货数据+ARIMA对比'),
    201: ('X5', '外汇管理局文件'),
    205: ('X5', '上交所公告查询统计'),
    209: ('X6', '央视网新闻联播'),
}

compatible = []
incompatible = []
for item in all_items:
    qid = item['id']
    if item['file'] != '无':
        item['verdict'] = 'X0'
        item['reason'] = '有附件(图片/音频/视频/PDF/DOCX等)'
        incompatible.append(item)
    elif qid in rules:
        code, reason = rules[qid]
        item['verdict'] = code
        item['reason'] = reason
        if code.startswith('X'):
            incompatible.append(item)
        else:
            compatible.append(item)
    else:
        item['verdict'] = '?'
        item['reason'] = '未分类'
        compatible.append(item)

print(f"=" * 60)
print(f"FinGAIA 适配分析 - TradingCC 现有能力")
print(f"=" * 60)
print(f"总题数: {len(all_items)}")
print(f"可解(无需扩展): {len(compatible)}题")
print(f"不可解(需扩展): {len(incompatible)}题")
print(f"适配率: {len(compatible)/len(all_items)*100:.1f}%")
print()

print(f"=" * 60)
print(f"可解题目清单 ({len(compatible)}题)")
print(f"=" * 60)
for item in sorted(compatible, key=lambda x: (x['difficulty'], x['id'])):
    print(f"  [{item['id']:>3}] [{item['industry']}] 难度{item['difficulty']} | 能力:{item['verdict']}")
    print(f"    Q: {item['question'][:150]}")
    print(f"    A: {item['answer']}")
    print()

print(f"=" * 60)
print(f"不可解原因分布")
print(f"=" * 60)
reason_map = {
    'X0': '需要附件(图片/音频/视频/文档)',
    'X3': '需要视频理解',
    'X4': '需要PDF/DOCX解析',
    'X5': '需要特定网站深度浏览(监管/交易所/公司官网)',
    'X6': '需要非金融数据源(Wikipedia/YouTube/央视等)',
    'X7': '需要特定排行榜/龙虎榜(非akshare覆盖)',
}
reason_counts = Counter()
for item in incompatible:
    v = item['verdict']
    key = v.split('+')[0] if '+' in v else v
    reason_counts[reason_map.get(key, key)] += 1
for k, v in sorted(reason_counts.items(), key=lambda x: -x[1]):
    print(f"  {k}: {v}题")

print()
print(f"=" * 60)
print(f"可解题 - 能力需求分布")
print(f"=" * 60)
cap_counts = Counter()
for item in compatible:
    cap_counts[item['verdict']] += 1
for k, v in sorted(cap_counts.items(), key=lambda x: -x[1]):
    print(f"  {k}: {v}题")

print()
print(f"=" * 60)
print(f"可解题 - 行业分布")
print(f"=" * 60)
ind_counts = Counter(item['industry'] for item in compatible)
for k, v in sorted(ind_counts.items(), key=lambda x: -x[1]):
    print(f"  {k}: {v}题")

print()
print(f"=" * 60)
print(f"可解题 - 难度分布")
print(f"=" * 60)
diff_counts = Counter(item['difficulty'] for item in compatible)
for k, v in sorted(diff_counts.items()):
    print(f"  等级{k}: {v}题")
