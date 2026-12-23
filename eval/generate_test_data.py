import openpyxl, sys, io, json
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')

wb = openpyxl.load_workbook(r'D:\AI_\TradingAgents-CN-main\tradingcc\FinGAIA_%E5%85%AC%E5%BC%80%E9%A2%98%E7%9B%AE.xlsx')
ws = wb.active

# 36道可解题的ID及其能力标签
compatible_ids = {
    9: 'G', 16: 'H', 41: 'G', 43: 'G', 46: 'B', 48: 'G', 49: 'G', 54: 'G',
    69: 'A+C', 70: 'G', 77: 'A+F', 127: 'F', 139: 'A', 170: 'F', 172: 'F',
    173: 'A+F', 17: 'H', 20: 'F', 55: 'D', 75: 'A', 81: 'D', 91: 'F',
    124: 'F', 126: 'G', 192: 'A+F', 53: 'B', 63: 'A', 123: 'A', 128: 'D+F',
    142: 'A+F', 144: 'A+F', 161: 'A', 165: 'A+F', 167: 'A+F', 194: 'A+F',
    195: 'A+F'
}

all_items = []
for row in range(2, ws.max_row+1):
    qid = ws.cell(row, 1).value
    if qid in compatible_ids:
        item = {
            'id': int(qid),
            'industry': ws.cell(row, 2).value,
            'difficulty': int(ws.cell(row, 3).value),
            'question': ws.cell(row, 4).value,
            'answer': str(ws.cell(row, 5).value),
            'capability': compatible_ids[qid],
            'file': '无'
        }
        all_items.append(item)

# 按ID排序
all_items.sort(key=lambda x: x['id'])

output = {
    'name': 'FinGAIA-TradingCC适配测试集',
    'description': '从FinGAIA 150题中筛选出的36道TradingCC现有能力可直接作答的题目',
    'total': len(all_items),
    'source': 'SUFE-AIFLM-Lab/FinGAIA (arXiv:2507.17186)',
    'capability_legend': {
        'A': 'akshare获取A股/港股/期货行情数据',
        'B': 'Yahoo Finance获取美股数据',
        'C': '技术指标计算(MACD/RSI/KDJ/Boll/MA)',
        'D': '基本面数据(财务报表/估值)',
        'F': 'bash执行Python(scipy/numpy/pandas/statsmodels)',
        'G': 'LLM内置知识(法规/常识/金融理论)',
        'H': 'bash+curl有限网页访问'
    },
    'difficulty_legend': {
        1: '基础业务分析',
        2: '资产决策支持',
        3: '战略风险管理'
    },
    'questions': all_items
}

output_path = r'D:\AI_\TradingAgents-CN-main\tradingcc\eval\fingaia_tradingcc_36.json'
import os
os.makedirs(os.path.dirname(output_path), exist_ok=True)

with open(output_path, 'w', encoding='utf-8') as f:
    json.dump(output, f, ensure_ascii=False, indent=2)

print(f"已生成测试文件: {output_path}")
print(f"题目数: {len(all_items)}")
print()

# 统计
print("=== 行业分布 ===")
for k, v in Counter(i['industry'] for i in all_items).most_common():
    print(f"  {k}: {v}")

print("\n=== 难度分布 ===")
for k, v in sorted(Counter(i['difficulty'] for i in all_items).items()):
    print(f"  等级{k}: {v}")

print("\n=== 能力分布 ===")
for k, v in Counter(i['capability'] for i in all_items).most_common():
    print(f"  {k}: {v}")

print("\n=== 题目ID列表 ===")
print([i['id'] for i in all_items])
