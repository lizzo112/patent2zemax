# 光学专利 → Zemax 桌面软件

一个原生 Windows 桌面软件（PySide6 / Qt）：直接打开本地中英文 PDF，生成可编辑、可追溯的光学处方，校验后通过 ZOS-API 建立镜头文件，并在保存后重新打开核对。桌面版不使用浏览器、WebView 或 HTTP 服务。

GitHub 仓库包含源码、测试、标准处方示例和文档。首次克隆后运行 `setup.cmd` 安装依赖，再运行 `start.cmd` 启动桌面版；需要 EXE 时运行 `build-desktop.cmd`。原始专利 PDF、已生成的软件包、个人配置、缓存和验证输出保留在本地，不随源码提交。需要样本时可自行将 PDF 放入 `专利/`，或在软件中直接打开；依赖本地 PDF 的测试会在样本缺失时跳过。

**当前是需要原文核对的规则 + 离线 OCR 版本。它不是“任意专利一键无误复现”工具。Zemax 写入端已实机验证，复杂专利识别仍可能需要补录。**

## 立即使用

免安装版可从 [GitHub Releases](https://github.com/lizzo112/patent2zemax/releases) 下载，解压整个文件夹后运行 `Patent2Zemax.exe`。

双击项目的 `光学专利识别.lnk` / `start.cmd`，或直接运行 **`dist/0.2.15/Patent2Zemax/Patent2Zemax.exe`**。
EXE 版本自带 Python、Qt 和离线 OCR 模型；分发时必须复制整个 `Patent2Zemax` 文件夹（包括 `_internal`），不能只复制 EXE。

0.2.15 修复 L3～L5 批量测试发现的表格漏行、系数表头、跨页实例及日文分行处方问题；需重新识别旧文件，详见 [验证记录](docs/L3-L5验证.md)。

0.2.14 补充没有独立面号列的 R/D/N/V 等式处方识别，US4213674 三例各识别 7 面，并排除像差表与权利要求重复表。需开启离线 OCR 重新识别；第三例 R3 存在原文符号差异。详见 [验证记录](docs/US4213674验证.md)。

0.2.13 支持英文扫描件的横排面号、纵排字母系数、跨栏分组表和英文阶次说明，局部复核 F-number/F# 及公式；US20250004256A1 三例分别识别 16/16/18 面、9/11/11 个非球面，F 数为 1.9/2.0/1.9。请开启离线 OCR 重新识别，旧草稿不自动更改。详见 [验证记录](docs/US20250004256A1验证.md)。

0.2.12 支持 K值等圆锥系数表头，修复 OCR 跨页续表、伪空列和末面/像面合并，CN218158525U 五例各 18 面、10 个 K 值、70 个高阶系数。

0.2.11 导入不再补填口径、视场和波长：已知值直接写入，缺失项提示后跳过，保留 Zemax 新建镜头自身初始设置并记录；已知光阑半口径可直接采用光阑尺寸孔径。

0.2.10 对非球面系数表的模糊表头进行 600 dpi 局部复核，独立识别字母与下标，恢复 A8 等阶次并保留来源；缺项提示明确面号和阶次。

0.2.9 支持 PDF 滚轮连续跨页阅读，页码下箭头加页、上箭头减页，滚动时同步显示当前页码。

0.2.8 支持旧式 c/t/s 曲率与跨行材料表，按 R=1/c 换算半径、恢复胶合界面与光阑，并合并重复处方。US3489488 识别为两套各 11 面处方。详见 [旧式曲率表验证](docs/旧式曲率表识别验证.md)。

0.2.7 修复小参数行的 Fno 识别（包括 US20130063829A1 第一例 1.85、第二例 1.83），全视场角大于 60° 时自动开启 Real 光线瞄准，并将其纳入 .zmx 回读校验。请重新识别 PDF，旧草稿不会自动修正。详见 [Fno 与光线瞄准验证](docs/Fno与光线瞄准验证.md)。

0.2.6 支持缺少外部参数时提示并继续导入，材料不再要求谱线定义。输出同时保留原始处方与本次导入设置。详见 [缺项导入说明](docs/缺项导入说明.md)。

0.2.5 新增旋转附图的方向识别、波长图例与像高标注读取，并按正文图号关联实施例；所选处方页以外的相关附图会自动补查。系统参数显示缺项原因，点击波长/视场可追溯来源。详见 [附图参数识别验证](docs/附图参数识别验证.md)。

0.2.4 增加英文双栏扫描件的表格定位与高清局部 OCR，支持跨栏续表、两类面号、空白材料列、小字号系数下标及含奇次项非球面。验证涵盖两份不同英文专利与布局变体，规则不依赖专利号。详见 [通用识别验证记录](docs/扫描专利通用识别验证.md)。

0.2.3 将镜头输出改为 Zemax 原生保存的 `.zmx`；加载处方后“导入 Zemax”即可点击，点击时自动校验并解释缺项，无需先单独校验。

0.2.2 补齐 CN218848437U 三个实施例的系统参数、材料、A–F 非球面系数和六波长；支持跨页系数续表、像面半口径、物距缺失默认无穷远，并显示原文来源与建模默认值。

0.2.1 修复系统深色主题下白底白字的问题；PDF 新增放大、缩小、整页与适合宽度按钮，并显示当前模式或缩放比例。重复点击适合宽度会重新适配并恢复水平位置。新版单独存放，旧版窗口和已保存文件保留。

1. 先点击“接口演示”，再点击“校验处方”“导入 Zemax”。这会创建独立 API 会话和新文件。
2. 从左侧专利库选择 PDF；也可以点击“打开 PDF”选择任意本机文件，或打开 JSON。
3. 可指定 PDF 页码，例如 `8-14`。扫描版或正文含图片表格时勾选“启用离线 OCR”。
4. 选择实施例，在“系统参数 / 面数据 / 材料 / 非球面”中核对并补齐数据。点击数值会显示来源页与原文；打开的 PDF 与处方来源匹配时可自动跳页。
5. 点击“导入 Zemax”，缺少外部参数时集中提示默认设置，可修改后继续；无需逐面确认材料谱线或先勾选核对框。关键处方数据错误仍需修正。
6. 通过原生文件对话框选择导出目录，软件创建独立子文件夹，生成 `lens.zmx` 和 JSON 校验报告。在“校验与导入结果”点击“打开导出文件夹”。

EXE 用户无需安装 Python。源代码运行方式：安装 64 位 Python 3.11，运行 `setup.cmd`，然后 `start.cmd`。Zemax 功能需要本机安装 OpticStudio 及有效的 API 许可证；识别和校验可独立运行。

通过窗口右上角“Zemax 设置”指定安装路径和材料目录，“检测连接”验证 API 许可证。也可使用 `config.local.json`。直接运行 EXE 时，配置和缓存位于 EXE 所在目录；通过项目 `start.cmd` 启动时位于项目目录。请将软件放在可写入的普通目录。

### 开发与打包

```powershell
.\.venv\Scripts\python.exe -m patent2zemax desktop
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip install "pyinstaller>=6,<7"
.\.venv\Scripts\python.exe -m PyInstaller Patent2Zemax.spec --noconfirm --distpath dist/0.2.15
```

或运行 `build-desktop.cmd`。原网页原型仅保留作开发参考，不随桌面版启动。桌面任务直接调用识别、校验模块；Zemax 在独立的隐藏进程中执行，打包后也使用同一个 EXE 的 worker 入口，不依赖外部 Python。

桌面版验证：187 项自动测试通过，包含已有中文专利与界面回归，以及英文扫描表、布局变化、损坏系数和奇次项编辑测试。包含 Fixed / Model 的接口演示及含奇次项 A1–A16 的扩展演示通过本机 Zemax `.zmx` 保存回读验证；人工接口演示不等同于完整专利光学复现。

打包规则限定运行库搜索路径，避免把开发工具中的同名 ICU DLL 混入 Qt。每次重新打包会重建 `dist/0.2.12/Patent2Zemax`，请先保留该目录内自己的配置和输出。

## 已实现

- 中英文原生 PDF 文本、规则表格、无框线处方表；按 PDF 页码追溯。
- RapidOCR 离线扫描识别，图片表格与文字混排；安装缺失时可退回 Windows OCR。
- 有框线图片表格按几何单元格重组，处理科学计数法跨行。PDF 的特殊负号、全角数值、`E/D` 指数、`Infinity` 统一转换。
- 实施例候选分离、跨页处方续表、横排和转置的非球面系数表。
- 按实施例前后文识别单位、焦距、总长、F/#、EPD、物距、像圈、全/半视场和波长；无明确物距默认无穷远，有无法解析的物距声明仍保留空白。
- Standard 球面/平面、Even Asphere 的 A2–A16、Extended Odd Asphere 的 A1–A16、独立或重合的 STOP。
- AGF 材料目录精确匹配：唯一匹配牌号使用 Fixed；明确 nd/Vd 使用 Model；三个 Vary 始终关闭。空气单独处理。
- 导入前校验：缺值、面号缺失、多个光阑、材料冲突、非球面公式和幂次、负间隔、无效口径等。
- 单位统一到 mm；非球面系数按 `A[n]_mm = A[n]_source × scale^(1-n)` 转换。
- 保存后回读单位、物距、孔径、视场、波长、面型、R、T、k、系数、STOP、材料求解和 Vary 状态。
- 对每个视场/波长追迹中心和四条 0.9 瞳坐标光线；计算 EFL 和几何总长，列出与专利目标的差异。
- 原生 Qt 桌面界面、内嵌 PDF 阅读器、文件打开/保存对话框、后台识别、JSON 编辑、Zemax 设置、独立 Zemax 子进程。无需网页服务。

## CN218848437U 验证

在新版重新打开 PDF，选择第 `6-14` 页并勾选离线 OCR（第 9 页公式是图片），即可识别三个实施例。每例应有 10 个处方面、5 个非球面、30 个高阶系数、5 个 Model 介质和六个波长。像面单独保存并写入 Zemax 的像面行。

三个实施例保存后回读均一致；59° 边缘视场基础追迹仍有错误或遮拦，不能据此宣称全视场像质复现成功。原始厚度合计与文字 TTL 有差异，软件保留原处方并提示。详细数据与验证范围见 [验证记录](docs/CN218848437U验证记录.md)。

## 两个可运行示例

### `examples/demo.json`

人工构造的 4 面接口演示，包含球面、非球面、STOP、SCHOTT N-BK7 Fixed 和 nd/Vd Model。它不对应任何真实专利。

实机验证结果：保存后回读无差异；2 个视场 × 3 波长 × 5 条光线 = 30 条光线无追迹错误或遮拦。

### `examples/cn112859299a-embodiment1-reviewed.json`

来自现有样本 CN112859299A 第一实施例。13 个光学面、8 个非球面、面 3 为 STOP。处方及系数对照 PDF 第 9、10 页核对；面形公式见第 8 页。OCR 将 A8 列名识别为 `as`，示例中的 A8 数值已人工核对并保留来源。

**该示例含明确假设**：无穷远物方、F/d/C 三波长、仅轴上视场、材料按 nd/Vd Model 且 dPgF=0、未给口径由 Zemax 计算。它不验证近红外、全视场像质或原设计的完整材料色散。

本机 OpticStudio 2025 R1 实测：

| 检查 | 结果 |
|---|---|
| 保存后参数与求解回读 | 无差异 |
| 有效焦距 | 8.03214772 mm；专利为 8.06 mm，差约 0.346% |
| 几何总长 | 22.5 mm，与专利值一致 |
| 轴上基础追迹 | 15 条测试光线无追迹错误或遮拦 |

追迹通过仅表示测试光线成功到达像面，不表示已合焦或像质符合专利。程序不会为了得到相近焦距或像质而自动改变处方、调焦、替换玻璃或优化。

## 命令行

在项目目录执行：

```powershell
.\.venv\Scripts\python.exe -m patent2zemax doctor
.\.venv\Scripts\python.exe -m patent2zemax doctor --connect
.\.venv\Scripts\python.exe -m patent2zemax serve
.\.venv\Scripts\python.exe -m patent2zemax extract "专利/非球面/CN112859299A.pdf" --pages 8,9,10 --ocr --output output/extraction.json
.\.venv\Scripts\python.exe -m patent2zemax validate examples/demo.json
.\.venv\Scripts\python.exe -m patent2zemax export examples/demo.json --output output/my-first-lens
.\.venv\Scripts\python.exe -m patent2zemax export examples/cn112859299a-embodiment1-reviewed.json --output output/my-cn-example
.\.venv\Scripts\python.exe -m pytest -q
```

`export --output` 必须指定尚不存在的目录，防止覆盖先前结果。导入失败时不会覆盖用户已打开的光学系统。CLI 不会弹出可见的 Zemax 编辑器窗口，生成文件可以随后在 OpticStudio 中打开。

标准 JSON 的 `surfaces` 只包含实际光学面，包括 STOP、滤光片和保护玻璃的界面；不包含物面和像面。最后一行的 `thickness` 是到像面的间隔。材料属于该面之后的介质，不能把一块玻璃的材料填到前后两面。

数值型 `radius=0` 被认为有歧义；平面必须显式写 `"Infinity"`。JSON 中不可使用 NaN 或数值 Infinity。详细字段见 `docs/prescription.schema.json`。

## 当前限制与下一步

- 未接入通用视觉大模型。OCR 不确定的字形（O/0、S/5、A8/as）、遗漏负号、失真的指数不能保证自动修复；禁止仅凭识别分数放行。
- 已验证中文样本的 4 个实施例分离、英文文字表和英文扫描处方提取。扫描样本仍有未读出的系数、漏行或模糊表头；不得把所有候选都当作完整处方。
- 支持根据明确的“字母分别对应几阶”说明映射 A–F，并接续带面号的跨页系数表；复杂无框线系数表、跨多栏不规则表格仍需要进一步适配。未提供明确公式或阶次时会阻止导入。
- 扫描 PDF 可以仅选择处方/公式/系数页，减少 OCR 时间。未勾选 OCR 时，图片中的数据不会被填成零。
- 导入前可确认缺项默认值：物距 Infinity、口径 EPD 1 mm、单波长 0.5875618 μm、轴上视场。已识别有效数据保留。材料直接使用折射率和阿贝数，不检查谱线定义，dPgF 留空采用 0；色散范围超出常用模型范围时仅提示。默认值不等于专利原始数据。
- 只支持同轴顺序折射系统；不支持自由曲面、衍射、任意归一化非球面、超过 A16、镜面折返、负间隔、变焦多配置。
- 输入牌号存在但未找到目录，或目录 nd/Vd 与原文冲突时，停止导入。当前冲突阈值为 nd 0.00051、Vd 0.051；根据具体专利精度可改进。
- 仅核对 EFL 和几何总长，暂未实现完整 BFL、MTF、畸变、相对照度的自动验收。
- `source_conflicts` 表示未解决的来源矛盾。修正相关数据、核对来源后可在 JSON 页移除已解决的条目，再重新校验。
- 提供便携式 EXE 文件夹，尚未制作安装向导。自动测试不需要 Zemax，真正的 API 测试需 `doctor --connect` 或导入示例。

建议下一步以现有专利建立人工标注集，分别统计参数识别准确率、完整实施例通过率和写入一致率，优先扩展那些阻止完整导入的表格样式。

## 项目结构

```text
patent2zemax/
  models.py        标准数据和严格数值解析
  document.py      PDF 提取、页面渲染、OCR 调度
  ocr.py           离线 OCR 与图片表格单元格重组
  parser.py        中英文处方与系数关联
  parameters.py    实施例系统参数、波长列表和明确阶次映射
  catalogs.py      AGF 目录与材料决策
  validation.py    光学校验、单位换算
  zemax.py         ZOS-API 写入、回读和基础追迹
  desktop.py       原生 Qt 窗口、PDF 阅读、表格和校验交互
  desktop_service.py  本地文件操作、后台识别和独立进程调度
  desktop_entry.py  源码 / EXE 统一启动入口
  server.py        早期网页原型（桌面版不使用）
  cli.py           命令行入口
  web/             早期网页界面（桌面版不使用）
examples/          人工演示、已核对专利处方
tests/             数值、材料、非球面、表格和回读回归测试
docs/              数据格式与开发记录
专利/              原始样本（保留原文件）
output/            草稿、缓存、镜头、日志与核对报告
```

## 参考接口

- [Ansys Python 接入指南](https://optics.ansys.com/hc/en-us/articles/42661756633619-Getting-started-with-Python)
- [Ansys 模型玻璃说明](https://optics.ansys.com/hc/en-us/articles/42661781831571-How-to-use-the-Model-Glass)
- [Ansys ZOS-API 样例](https://optics.ansys.com/hc/en-us/articles/42661773562899-Sample-code-for-ZOS-API-users)
- [RapidOCR 1.4.4 模型与调用文档](https://rapidai.github.io/RapidOCRDocs/v1.4.4/model_list/)
- [Qt 原生表格组件](https://doc.qt.io/qtforpython-6/PySide6/QtWidgets/QTableWidget.html)
- [PyInstaller 打包文档](https://www.pyinstaller.org/en/stable/usage.html)

ZOS-API 字段还依据本机安装的接口程序集和 Python 示例检查，并在实际许可证会话中验证。
