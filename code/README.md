# 代码说明

本目录是论文《基于风险分位校准与选择性合同调整的微网购电调控研究》的源码，保持可在线阅读、可逐行 diff 的纯文本形式。

完整的数据与中间结果（`.npz` 轨迹、`.xlsx` 结果表、`.mat` 核验输入）在仓库根目录的 `我的支撑材料.rar` 里，解压后结构与下面的说明一致。

## 环境

```bash
python -m pip install -r requirements.txt
```

`requirements.txt` 固定了论文运行时的版本：`numpy==2.3.5`、`scipy==1.18.1`、`openpyxl==3.1.5`、`matplotlib>=3.8`。Python 3.12 下验证通过；MATLAB 脚本需要 Optimization Toolbox。

## 文件

| 文件 | 作用 |
| --- | --- |
| `main.py` | 主实验：问题一 LP + 问题二/三/四的滚动策略回测，输出各策略 json 与轨迹 npz |
| `experiments.py` | 训练段 / 验证段的分段实验（`--mode train|verify`） |
| `figures.py` | 生成论文中的图 |
| `导出五份结果.py` | 从原题附件（附件 1—5）导出 result1—result4-3 五份结果表 |
| `核对结果文件.py` | 校验输出文件与论文口径一致 |
| `run_native_microgrid_checks.m` | MATLAB 原生实现的问题一校验 |
| `run_numerical_review.m` | MATLAB 数值复核（LP 与 MILP 对照、残差检查） |
| `params/四问主方案参数.json` | 四问主方案的冻结参数（选参区间、验证区间、分位、误差秩等） |
| `params/selection_frozen_before_validation.json` | 选参在验证前冻结的记录 |
| `params/训练段112候选费用.csv` | 2—4 月训练段的候选方案费用 |
| `支撑材料文件列表.txt` | 完整支撑材料清单（含 rar 内的数据文件） |

## 运行顺序

```bash
# 1. 主实验（--output-dir 必须是空目录）
python main.py \
  --data-dir  <题目数据.npz> \
  --parameters params/四问主方案参数.json \
  --output-dir out/main

# 2. 训练段 / 验证段分段实验
python experiments.py --data-dir <题目数据.npz> --mode train  --output-dir out/train
python experiments.py --data-dir <题目数据.npz> --mode verify --output-dir out/verify

# 3. 生成图
python figures.py

# 4. 导出五份结果表（需要原题附件目录）
python 导出五份结果.py \
  --data-dir   <含附件 1—5 的目录> \
  --replay-dir out/main \
  --output-dir out/results
```

`main.py` 的 `--data-dir` 实际指向一个 `.npz`，内含 `L`、`V`、`P`（形状 `365×144`）与 `F`（`365×4×24`）、`fixed`（`144`），分别对应全年 10 分钟负荷、光伏实现值、电价、每日四次光伏预报与固定电价。这个 npz 由赛题原始附件转换而来，转换过程见 `导出五份结果.py`。

## 复现要点

- **参数在训练段冻结**：`params/` 里的选参记录先于验证段生成，验证时不得依据验证表现重选；`main.py` 里对误差秩与分位有断言，违反会直接报错
- **边界口径**：可用储电区间 1200—10800 kWh、功率上限 5000/6 kWh 每 10 分钟、充放电效率 0.9
- **信息边界**：任何"提前看到当天真实曲线"的写法都只用于事后对照，不计入策略成绩
- **可复现性检查**：`main.py` 启动时会用 `params` 里的 `q1.verified_cost` 校验第一问成本，偏差超过 `1e-7` 会中止

## 许可

代码采用 [MIT 许可证](../LICENSE)；论文与图表采用 [CC BY-NC 4.0](../LICENSE-PAPER.md)。
