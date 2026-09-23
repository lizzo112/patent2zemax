# 0.2.7：Fno 识别与自动光线瞄准

US20130063829A1 的 PDF 第 14 页，TABLE 1 明确写 Fno=1.85，TABLE 3 是 Fno=1.83。前一页的 Fno≤1.85 是约束范围，不能替代实施例表中的值。

第一例漏识别的直接原因是整栏 OCR 将小字号数字 1.85 读成 1.8.5，严格数值解析拒绝了该字符串。现在对短小的两列参数行定位数字区域，以 600 dpi 重新读取，不通过删除小数点或固定替换字符串修复。重新识别后的原始 OCR 与修复值均留在提取记录里，处方参数可追溯 PDF 页码与区域。

同时支持 Fno、F No.、F.No.、F/#、F#、F-number、F number、光圈、F数，以及结构化两列系统参数表。不会将带不等号的约束、数值范围或损坏数字当成确定 F/#；不同实施例保持各自数值。

按用户设定的导入规则：

- 明确全视场角大于 60°：开启 Real 实际光线瞄准。
- 等于 60°或小于 60°：保持 Off。
- 明确半视场角：乘 2 后判断。
- 角度视场：按最大离轴角的两倍判断；X/Y 均非零时使用 Zemax 的方向余弦约定合成离轴角。
- 只有像高或无法确定全角/半角的 FOV：不擅自转换为角度。

规则在每次实际导入时根据当前处方计算，适用于新识别数据和人工编辑后的数据；不依赖专利号。原文已识别的角度与所输入角度视场都参与判断。界面与导入设置记录显示触发原因，`.zmx` 保存后重新打开检查 RayAiming 状态，开启失败会成为回读差异。

API 使用本机 ZOSAPI_Interfaces.dll 的 `ISDRayAimingData.RayAiming` / `RayAimingMethod.Real`。模式含义与角度约定参考 [Ansys Ray Aiming](https://ansyshelp.ansys.com/public/Views/Secured/Zemax/v251/en/OpticStudio_User_Guide/OpticStudio_Help/topics/Ray_Aiming.html) 与 [Field Angles and Heights](https://ansyshelp.ansys.com/public/Views/Secured/Zemax/v26103/en/OpticStudio_User_Guide/OpticStudio_Help/topics/Field_Angles_and_Heights.html)。60°阈值是本软件按用户要求采用的策略，并非 Zemax 的通用强制规则。开启光线瞄准不保证任意处方都能完成光线追迹。

## 验证

164 项自动测试通过，包含不同 Fno 写法、小参数行真实图像 OCR、两实施例数值隔离、范围条件与损坏数字、60°边界、负半视场角、对角视场以及像高不误触发。

打包版完整自检通过：PDF 预览、离线 OCR、原有 CN218848437U 与 US7423819 回归，以及从 US20130063829A1 PDF 重新提取的两例 F/# 均通过，界面往返值保持为 1.85 / 1.83。记录和截图位于 `output/desktop-smoke-0.2.7/`。

打包版 0.2.7 通过本机 Zemax 原生保存、重新打开四组人工接口测试处方，均无回读差异：

| 输入 | RayAiming 回读 | 孔径回读 |
|---|---|---|
| 全视场 60° | Off | ImageSpaceFNum，1.85 |
| 全视场 60.001° | Real | ImageSpaceFNum，1.85 |
| 半视场 31° | Real | ImageSpaceFNum，1.85 |
| 仅像高 100 mm，没有角度数据 | Off | ImageSpaceFNum，1.85 |

报告位于 `output/ray-aiming-api-0.2.7/summary.json`。这些是验证写入功能的人工处方，不是 US20130063829A1 全镜头复现的证明。

使用新版后需重新识别 PDF；已保存的旧草稿不会自动替换 OCR 数字。仍然需要补录的光阑、介质或附图识别冲突按照既有校验规则处理，本次不默认为已核对。
