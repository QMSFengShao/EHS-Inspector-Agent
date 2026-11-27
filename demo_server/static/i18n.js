/* EHS Inspector v0.5.1 bilingual interface.
 * Domain content and legally authoritative citations are never machine-translated
 * by this client. Model narrative language is selected explicitly by the API.
 */
(() => {
'use strict';
const translations = {
 '模型与 API 设置':'Model & API settings',
 '关闭模型设置':'Close model settings',
 '云端模型配置与状态均在这里管理；访客 API Key 不存入检查历史。':'Manage cloud model configuration and status here. Visitor API keys are never stored in inspection history.',
 '打开模型与 API 设置':'Open model & API settings',
 '当前现场照片':'Current site photo','更换图片':'Change photo','重新分析':'Analyze again',
 '启用本地法规库核查':'Use local legal-reference RAG',
 '手动查阅法规':'Look up regulations',
 '（读取法规库中）':'(Loading references)',
 '（法规库未就绪）':'(Legal index unavailable)',
 '（历史引用目录可用，政府来源待核验）':'(Legacy reference index available; official sources not verified)',
 '检索条文与历史报告引用仅作核查线索；具体适用性和有效版本需专业人员确认。':'Retrieved provisions and historical citations are reference leads. Applicability and version must be independently verified.',
 '我确认拥有这组照片的上传与 AI 分析权限':'I confirm authority to upload and analyze these images',
 '我已获授权，同意照片经本站发送至所选云端模型':'I am authorized and consent to sending images via this site to the selected cloud model',
 '选择模型':'Choose model',
 '本机记录与现场备注':'Local records & site notes','可离线使用':'Works offline',
 'API / CONFIGURATION':'API / CONFIGURATION',
 '正在检查 API 配置':'Checking API configuration',
 '后端模型设置':'Model settings',
 '本机自动保存 · 原图与检查记录':'Local auto-save · Original photos and inspection records',
 '现场人工记录（无需网络，每张照片独立保存）':'Site notes (offline; saved separately per photo)',
 '记录设备、位置、测量情况与待复查事项；本机自动保存，不触发模型分析。':'Record equipment, location, measurements and follow-up items. Local save only; no AI call.',
 '本地持久化检查记录':'Local inspection record storage',
 '本机历史记录仍在，支持断网后恢复':'Local history remains available, even without connectivity.',
 '检查记录初始化中':'Loading local records',
 '正在初始化本地证据存储…':'Initializing local evidence storage…',
 '已保存的检查批次':'Saved inspection batches',
 '读取本机历史记录中…':'Loading saved inspection batches…',
 '恢复所选批次':'Restore selected batch',
 '导出完整 ZIP（含原图）':'Export full ZIP (including original photos)',
 '删除所选本机记录':'Delete selected local record',
 '人工重新排队中断任务':'Manually requeue interrupted tasks',
 '请求浏览器持久存储':'Request persistent browser storage',
 '原始照片及结果仅写入当前设备、当前浏览器配置文件的 IndexedDB，不会为了保存而上传。关闭网页后可恢复；换设备或清理浏览器数据不会自动迁移。数据未额外加密，定期导出 ZIP 并妥善保管。网络中断后不会自动重复调用付费模型。':'Original photos and results are saved to IndexedDB in this browser profile, not uploaded for storage. They can be restored after closing the page, but do not transfer to another device. Data are not separately encrypted. Export and protect ZIP backups regularly. Paid AI calls are never automatically repeated after interruption.',
 '当前设备离线：仍可整理现场照片与人工记录。云端分析暂不可用，已保存任务不会自动重试。':'Device offline: you can still organize site photos and notes. Cloud analysis is unavailable and saved tasks will not auto-retry.',
 '全部已分析 · 如需重跑请重新选择图片':'All analyzed · Reselect images to rerun',
 '无待分析任务 · 失败项需人工确认后重新排队':'No pending tasks · Manually review failed tasks before retrying',
 '结果未确定／可能已计费':'Outcome unknown / May be billed',
 '本机自动保存已启用 · 待选择现场照片':'Local auto-save ready · Select site photos',
 '本轮已结束，历史记录仍保留在本机，可随时恢复或删除':'Session ended; local history remains available to restore or delete.',
 '正在保存原始照片与检查记录…':'Saving original photos and inspection records…',
 '正在保存记录…':'Saving local record…',
 '正在整理原图、复核备注及完整 JSON；整个过程不上传服务器…':'Preparing original photos, review notes and JSON locally; no upload…',
 'ZIP 备份已生成（含原图、哈希、AI 结果、人工备注）':'ZIP backup prepared with original photos, hashes, AI results and human notes.',
 '本机检查记录已恢复。中断/失败任务不会自动重试，重新分析可能产生额外费用。':'Local record restored. Interrupted tasks will not auto-retry; rerunning may incur charges.',
 '结束本轮（本机历史保留）':'End inspection (keep local history)',
 '演示服务器不建立照片存档；原始照片自动保存在当前浏览器本地。':'The demo server does not archive images. Original photos are saved locally in this browser.',
 '没有已保存的检查记录':'No local inspection records',
 '上次请求中断，服务端结果与费用状态未知。不会自动重新调用模型。':'Last request was interrupted; server outcome and charges are unknown. The model will not be called again automatically.',
 '本机存储尚未初始化，请稍后重试':'Local storage is not initialized; please retry.',
 '没有可导出的检查照片':'No images available to export',
 '人工现场复核':'On-site human review',
 '离线':'Offline',
 '已保存':'Saved',
 '专业安全检查智能体 · 演示版':'Professional Safety Inspection · Demo',
 '工程验算 · 设备禁用筛查 · 规范文书':'Engineering · Restricted Equipment · Documents',
 '正在检查 API 配置':'Checking API configuration',
 '工业安全 · 视觉证据分析':'INDUSTRIAL SAFETY · VISUAL EVIDENCE',
 '从一张现场照片，':'Start with a site photo,',
 '发现值得核实的风险线索。':'identify risks worth checking.',
 '让视觉大模型先自由观察，再按照专业检查规则逐项复查。每一条发现都保留证据描述、局限和人工审核空间。':'An AI vision model first observes the scene, then reviews a professional checklist. Every finding retains the visual evidence, uncertainty, and a place for human verification.',
 '场景识别':'Scene classification','双通道检查':'Two-pass inspection','人工复核':'Human review',
 '视觉分析工作台':'Visual inspection workspace','选择分析素材':'Choose an image','每次分析 1 张':'One image per request',
 '选择图片来源':'Select image source','预置示例':'Sample images','参观者上传':'Upload your images',
 '工业车间出入口场景':'Industrial workshop entrance','带式输送机现场':'Conveyor system','配电设备房间':'Electrical room',
 '出入口':'Entrances','机械设备':'Machinery','配电设施':'Electrical equipment',
 '三张图片均为 AI 生成的教学演示素材，不代表真实企业现场或已确认的隐患。':'All three images are AI-generated examples. They are not real enterprise evidence or confirmed hazards.',
 '点击选择或拖入多张现场照片':'Click or drop site photos here',
 'JPG / PNG / WebP · 单张 ≤8 MB · 最多 8 张 · 按顺序分析':'JPG / PNG / WebP · 8 MB per image · Up to 8 · Sequential analysis',
 '请仅上传拥有使用权、且获准进行 AI 分析的照片。':'Only upload images you are authorized to process with AI.',
 '我确认拥有上传及分析这些图片的权限':'I confirm I am authorized to upload and analyze these images',
 '待分析图片队列':'Image analysis queue','批量图片分析状态':'Batch image analysis status',
 '重置队列（重新分析）':'Reset queue (reanalyze)','导出全部结果 JSON':'Export all results (JSON)',
 '当前图片结束后停止剩余任务':'Stop after the current image','待分析图片预览':'Image preview',
 '场景 A · 合成演示素材':'Scene A · Synthetic sample',
 '视觉模型 API 来源':'Vision model API source','视觉模型来源':'Vision model source',
 '服务器默认 / 访客自带 API':'Site API / Bring your own key',
 '模型提供方式':'Model provider mode','使用演示站 API':'Use site API','使用自己的 API':'Use your own API',
 '演示站视觉模型':'Site vision model','正在加载可用模型':'Loading available models',
 '思考强度：MAX（后台固定）· 模型越强，等待时间和 Token 开销可能越大。':'Reasoning effort: MAX (server-defined). Stronger models can take longer and cost more tokens.',
 'API 服务商':'API provider','请选择服务商':'Select a provider',
 '视觉模型 ID':'Vision model ID','填写支持图片的模型名称':'Enter a vision-capable model name',
 '请选择模型服务商。':'Choose a model provider.','本次使用的 API Key':'API key for this request',
 '仅本次请求使用，不保存':'Used for this request only; not stored',
 'API Key 会经过本站后端转发请求，不写入项目数据库；发送后输入框自动清空。请勿在不可信网站输入密钥。':'Your API key passes through this server, is not saved in the project database, and is cleared from the input after use. Do not enter keys on untrusted websites.',
 '本地法规文献 RAG':'Local legal-reference RAG','法规参考检索 · 本地 RAG':'Legal references · Local RAG',
 '源报告引用 / 待人工核验':'Report citations / Human verification required',
 '正在检查本机法规目录……':'Checking the local legal-reference index…',
 '关键词，如：输送机、防护栏杆、有限空间':'Keywords: conveyor, guardrail, confined space',
 '法规引用关键词':'Legal-reference keywords','本地检索':'Search local index',
 '随分析请求检索本地RAG：优先发送匹配的政府来源条文摘录和出处编号，旧报告目录只作线索；不会上传整份Word报告。模型引用仅为待人工核验的法规候选，可取消勾选。':'Use local RAG during analysis: send selected official-source excerpts and IDs. Legacy report references are only leads. No entire Word report is sent. All cited provisions require human verification.',
 '我确认已获授权，知悉图片将先发送至演示服务器，再转发给所选模型服务商进行分析':'I have authorization and understand that images pass through this server to the selected AI provider.',
 '开始视觉分析':'Start visual analysis',
 '采用 API 推理，不要求下载本地小模型。上传照片仅在点击“开始”后发送到所选服务；网页不主动建立照片存档。':'Inference uses an API; no local model download is needed. Photos are sent only after you start analysis. This website does not create a photo archive.',
 '模型运行状态':'Model status','重新检测':'Check again',
 '视觉模型':'Vision model','部署方式':'Deployment',
 '正在检查服务器默认 API 配置':'Checking the site API configuration',
 '分析结果与核查记录':'Results and review notes','尚未开始':'Not started',
 '准备好开始现场检查':'Ready to inspect',
 '选择演示图片，或让参观者上传一张现场照片。接通视觉模型后，系统将依次运行三步分析流程。':'Choose a sample image or upload a site photo. Once the model is configured, the system runs a three-stage inspection.',
 '识别场景与设备':'Identify scene and equipment',
 '开放式视觉分析':'Open visual analysis',
 '专业清单引导复查':'Checklist-guided review',
 '正在准备分析':'Preparing analysis',
 '模型正在处理视觉证据，结果仅用于提出检查候选。':'The model is reviewing visual evidence. Its findings are leads for human verification only.',
 '识别场景和设备':'Identify scene and equipment',
 '开放式视觉观察':'Open visual observation',
 '专业检查清单复查':'Professional checklist review',
 '未开始':'Not started','分析未完成':'Analysis incomplete','重新尝试':'Try again',
 '开放观察':'Open-pass findings','引导发现':'Guided findings','检查项':'Checklist items',
 '模型初步识别':'Initial model classification','国家淘汰设备目录候选':'Restricted / obsolete equipment leads',
 '视觉名称线索 · 非禁用结论':'Name-based leads · Not a prohibition finding',
 '开放式风险候选':'Open-pass risk leads','第一条检查通道':'Pass 1',
 '专业检查清单':'Professional checklist','第二条检查通道':'Pass 2',
 '法规参考检索结果':'Legal-reference search results','法规参考线索':'Legal-reference leads',
 '源文引用，非合规结论':'Source excerpts, not compliance findings',
 '法规核验尚未接入':'Formal legal verification is not implemented',
 '本次仅输出视觉证据和风险候选；不能据此认定违法、合规或设备安全。':'These are visual observations and risk leads, not findings of a violation, compliance, or equipment safety.',
 '人工复核备注（随结果导出，不上传服务器）':'Human review notes (exported locally; not uploaded)',
 '记录设备用途、现场核验结果、对 AI 判断的修正……':'Record equipment purpose, on-site verification and corrections to AI findings…',
 '↓ 导出 JSON 审核草案':'↓ Export draft review (JSON)',
 '完成本轮 / 清空结果':'End inspection / Clear results',
 '可靠性边界':'Reliability limits',
 '两条视觉通道使用同一个模型，不代表两名独立专家。模型可能漏检或误判；结论应由具名专业人员结合现场证据复核。':'Both passes use the same model, not two independent experts. AI can miss hazards or make mistakes. A named professional must review findings against site evidence.',
 '原型演示 · 非法定安全评价 / 检测 / 合规证明':'Research prototype · Not a statutory safety assessment, inspection, or certificate',
 '访问演示工作台':'Demo access','此演示站点已设置访问口令。':'This demo requires an access code.',
 '输入访问口令':'Enter access code','进入':'Enter',

 // App: dynamically generated UI states and inspection terminology
 '通用检查':'General inspection','电气设施':'Electrical systems','高处/平台':'Heights / platforms',
 '消防':'Fire protection','物料堆存':'Material storage','车辆':'Vehicles','压力设备':'Pressure equipment',
 '可见异常线索':'Visible risk lead','所拍范围未见异常':'No visible anomaly in view',
 '证据不足':'Insufficient evidence','不在画面内':'Not visible in frame','模型未完成':'Model did not complete',
 '等待上传现场图片':'Waiting for site images','待分析':'Pending','分析中':'Analyzing','完成':'Completed','失败':'Failed',
 '已经完成':'Completed','处理中':'Processing','已完成':'Completed',
 '开始':'Start','重新检测':'Refresh',
 '尚未配置模型':'No model configured',
 '请选择 API 服务商':'Select an API provider',
 '请选择服务商，然后填写该平台支持图片输入的模型 ID。':'Choose a provider and enter a model ID that accepts images.',
 '本机法规库尚未建立。':'Local legal-reference index is unavailable.',
 '请输入设备、风险或标准关键词。':'Enter an equipment, hazard or standard keyword.',
 '旧报告引用目录无匹配，继续检索官方来源条文。':'No legacy report reference match; searching official excerpts.',
 '查看政府发布原文':'View official source','查看官方页面':'View official page',
 '查看官方淘汰/限制目录':'View official restriction catalog',
 '未找到明确匹配项；不能据此断定没有适用法规。':'No precise match; applicable regulations may still exist.',
 '本机未找到法规库，请由管理员导入合法来源的法规条文。':'No local reference index found. An administrator must import authorized sources.',
 '读取站点配置中':'Loading site configuration','需要访问口令':'Access code required',
 '服务暂时不可用':'Service temporarily unavailable','未配置默认模型':'No default model configured',
 '准备模型请求':'Preparing model request','模型分析中':'Model analyzing',
 '分析失败':'Analysis failed','模型分析中断':'Model analysis interrupted',
 '部分检查未完成，正在继续其他项目':'Some checks failed; continuing with other items',
 '模型分析失败':'Model analysis failed','浏览器不支持流式读取。':'Streaming is not supported by this browser.',
 '模型没有返回完整结果':'The model did not return a complete result',
 '候选已生成':'Risk leads generated','部分检查未完成':'Some checks incomplete',
 '未能明确归类':'Not clearly classified',
 '可见对象':'Visible objects','未识别到明确的设备或对象。':'No identifiable equipment or objects.',
 '目录限制范围':'Catalog restrictions','核验状态':'Review status',
 '模型仅识别到可能相关名称；还需铭牌、工艺、接触物料及公告生效范围复核':'The model found only a potentially related name; verify the nameplate, process, materials, and effective scope.',
 '待核实风险':'Risk to verify','可见事实':'Visible evidence','不能确认':'Not established',
 '现场建议核实':'Recommended on-site checks','可能风险':'Potential risk',
 '局限':'Limitations','建议核实':'Verification needed',
 '模型未完成该条检查；不作为“未见异常”。':'The model did not complete this check; it is not evidence of no anomaly.',
 '开放通道没有提出风险候选。这不等于现场安全。':'The open pass found no risk leads. This does not mean the site is safe.',
 '本地硬规则':'Local safety rules','引用防错':'Citation safeguards',
 '模型输出过未经核验的法规或违法结论，相关文字已屏蔽。':'Unverified legal claims from the model were filtered.',
 'RAG引用':'RAG citation','下列条文为研究候选，未经人工适用性核验':'These provisions are research leads and have not been reviewed for applicability.',
 '本检查项暂无可确认关联的条文引用；不代表没有适用法规。':'No verified reference is linked to this check; regulations may still apply.',
 '政府来源原文':'Official-source text','原文位置':'Source location',
 '标准编号':'Standard number','源文引用':'Source quotation','编号':'Reference ID',
 '来源已抓取；条文适用性、有效版本仍待人工核验':'Source retrieved; applicability and current validity still need human review.',
 '源报告引用，尚未独立核验':'Legacy report citation; not independently verified.',
 '此图未匹配到明确的法规参考条目；不得据此推断没有适用标准。':'No clear reference was found for this image. Do not infer that no regulation applies.',
 '未命名依据':'Unnamed source','未知来源':'Unknown source','法规':'Regulation',
 '未知工艺/设备':'Unknown process/equipment','目录待核':'Catalog review pending',
 '提前采用新版标准的日期与适用性':'Publication dates and applicability of newer standards',
 '防火间距分类核验、禁止统一10米或任意减距':'Fire spacing requires case-specific verification',
 '已纠正无依据的断言，待现场专业核实':'Unsupported claim corrected; on-site verification required',
 '门洞、通道或出入口是否存在物理障碍？需辨别工程装置与堆放阻挡。':'Is a door, walkway, or exit physically obstructed? Distinguish designed mechanisms from stored objects.',
 '是否存在敞口、沟槽、绊倒点、湿滑或坠落危险？':'Are there open pits, trenches, trip hazards, slippery areas, or fall risks?',
 '可见风险处的警示、隔离措施情况如何？':'What warnings and barriers are visible around potential hazards?',
 '设备、构件、通道与物料之间是否存在不寻常的位置关系？':'Are equipment, structural parts, walkways, or materials positioned unusually?',
 '可触及的旋转、夹挤或往复运动部位是否存在防护疑点？':'Are reachable rotating, pinch, or reciprocating parts possibly unguarded?',
 '输送机滚筒、夹点、通道和物料散落区域有何可见异常？':'What anomalies are visible at conveyor rollers, nip points, walkways, or spilled materials?',
 '机械设备周围的人员通道、危险区域隔离如何？':'Are pedestrian paths and hazardous zones around machinery separated?',
 '电气柜开启、裸露部件、线缆及绝缘损伤是否可见？':'Are open panels, exposed parts, cables, or damaged insulation visible?',
 '电气设施周边是否存在水、植被、积尘或通道受阻？':'Are water, vegetation, dust, or blocked access visible near electrical equipment?',
 '接地连接外观能否看见？实际有效性仍须检测。':'Are grounding connections visible? Their effectiveness still requires testing.',
 '平台、楼梯、沟坑边缘的围护情况如何？':'Are platforms, stairs, pits, and trench edges guarded?',
 '梯级、走道和作业通路是否存在可见损坏或障碍？':'Are steps and walkways visibly damaged or obstructed?',
 '消防出口、消防设施及通道是否可接近？':'Are exits, firefighting equipment, and access routes unobstructed?',
 '是否有可见的可燃物堆放和点火源接近线索？':'Are combustibles visibly stored near potential ignition sources?',
 '堆垛稳定性及对通道的影响如何？':'Do stockpiles appear stable and leave access routes clear?',
 '是否存在粉尘或物料积聚、洒落？':'Is dust or material buildup or spillage visible?',
 '厂内车辆与人员通道是否存在交叉或视线遮挡？':'Do vehicle and pedestrian routes intersect or have blocked sightlines?',
 '压力设备、气瓶和管线的外观支撑及防撞情况如何？':'Are pressure vessels, gas cylinders, and pipes supported and protected from impact?',

 // Engineering and document workbench (human-facing wording, not regulatory translations)
 '工程与文书工作台':'Engineering & document workbench',
 'v0.5.1 · 先核验工程事实，再使用条款，最后由专业人员审核':'v0.5.1 · Verify engineering facts, check source provisions, then obtain professional review',
 '返回视觉检查':'Back to visual inspection',
 '工程参数预核算 · 淘汰设备线索 · 规范文书':'Engineering estimates · Equipment catalog screening · Draft documents',
 '全部资料在本机网页与后端内存中处理，无需调用外部AI模型。所有计算都是预检辅助，':'Inputs are processed by the local web backend without an external AI model. All calculations are preliminary.',
 '不会自动批准消防间距减距或签发法律结论。':'The system cannot approve fire-spacing reductions or issue legal determinations.',
 '01 工程验算':'01 Engineering','02 禁用设备筛查':'02 Equipment screening','03 结构化撰写':'03 Draft documents',
 '建筑防火间距预核算':'Preliminary building fire separation check',
 '不同建筑组合、危险性类别和防火条件对应不同条款；无核实数值时不得自行套10米。能计算的值是':'Requirements depend on occupancy, fire classification and construction. Never assume a blanket 10 m requirement. The calculated value is',
 '实测－适用最小距离':'measured minus applicable minimum distance',
 '，不是凭照片推算的综合安全分。':', not an overall safety score inferred from a photo.',
 '企业名称':'Company','检查日期':'Inspection date','条款核算场景':'Code scenario',
 '其他建筑组合（由专业人员核实规则）':'Other building combinations (professional rule required)',
 '甲类厂房 → 人员密集场所（3.2.1）':'Class A factory → crowded occupancy (3.2.1)',
 '甲类厂房 → 明火或散发火花地点（3.2.1）':'Class A factory → open-flame or spark-producing location (3.2.1)',
 '建筑 A（主要厂房）':'Building A (main facility)',
 '建筑或邻近场所 B':'Building B or nearby occupancy',
 '名称':'Name','使用性质':'Occupancy / use','长度（米）':'Length (m)',
 '宽度（米）':'Width (m)','高度（米）':'Height (m)',
 '火灾危险性类别':'Fire hazard class','火灾危险性类别（需核实）':'Fire hazard class (verify)',
 '耐火等级':'Fire resistance rating','外墙与开口条件':'Exterior walls and openings',
 '如：破碎车间':'e.g., crushing workshop','如：粗加工生产':'e.g., mineral processing',
 '如：办公楼':'e.g., office building','办公、仓储、厂房等':'Office, warehouse, factory, etc.',
 '有/无防火墙、洞口等':'Fire wall, openings, etc.','防火墙、洞口等':'Fire walls, openings, etc.',
 '一级':'Grade I','二级':'Grade II','三级':'Grade III','四级':'Grade IV',
 '甲':'A','乙':'B','丙':'C','丁':'D','戊':'E',
 '其他建筑组合：录入专业人员核验的基准条款':'Other combination: enter the professionally verified baseline',
 '核验基准最小间距（米）':'Verified minimum separation (m)',
 '无资料就留空':'Leave blank if unknown',
 '现行规范编号':'Applicable standard ID','适用条号':'Applicable clause',
 '第几条/表几':'Clause/table number','政府发布/官方来源链接':'Official source URL',
 '审查人员':'Reviewer','具名设计/审核人':'Named engineer/reviewer','审核日期':'Review date',
 '确认以上规则及建筑类别已由具资格的专业人员核对（仍需人工签批）':'I confirm that a qualified professional verified these rules and building classifications (approval still required).',
 '申请有条件减距（仅当标准明确允许且措施可核验）':'Proposed conditional spacing reduction (only if the standard permits it)',
 '本案申请采用有明确条款的条件性减距':'Request a reduction supported by a specific provision',
 '拟采用的最低间距（米）':'Proposed minimum separation (m)',
 '减距条款标准':'Reduction standard','减距条号':'Reduction clause',
 '官方来源':'Official source','复核人员':'Reviewer','复核日期':'Review date',
 '已核对减距条款和适用场景':'Reduction provisions and scope have been reviewed',
 '所有附加构造/防火条件均已取得证据并核验':'All additional structural/fire-safety conditions have verified evidence',
 '计算并生成检查表行':'Calculate preliminary inspection row',
 '加入文书资料':'Add to document',
 '国家淘汰／限制设备及工艺筛查':'Restricted / obsolete equipment screening',
 '当前初批收录应急管理部2020、2024两批危化品目录共19条；未覆盖《产业结构调整指导目录》全部淘汰项及其他行业目录。机器“年限久”不等于国家禁用；应以型号、使用工艺、物料和限制范围核对。':'Current coverage: 19 entries from two 2020/2024 hazardous-chemical catalogs. The national industrial catalog and other sectors are NOT fully covered. Equipment age alone does not establish prohibition: verify model, process, materials and scope.',
 '设备或工艺名称':'Equipment or process','设备铭牌或工艺名称':'Nameplate / process name',
 '型号':'Model','型号、制造商等':'Model / manufacturer',
 '使用工艺':'Process','生产工艺/设备所在系统':'Process or equipment system',
 '接触物料':'Materials','如有易燃或有毒物料须注明':'Include flammable/toxic materials when relevant',
 '补充条件':'Additional facts','安全附件、例外情形、在役或新扩建':'Safety attachments, exceptions, existing/new installation',
 '已核实铭牌和设备型号':'Nameplate and equipment model verified',
 '已核实目录要求的适用范围与使用状态':'Catalog scope and operating status verified',
 '已核对官方目录相应条目和日期':'Official catalog entry and dates verified',
 '筛查可能命中的禁用／淘汰目录':'Screen for possible restricted catalog entries',
 '结构化撰写与Word导出':'Structured drafting and Word export',
 '分普通工业现场预检和危化品建设项目专篇资料整理两种模式。第二种参照':'Choose a general site precheck or a hazardous-chemical project design-data draft. The latter follows',
 '的章节和规范性格式要求，仅用于资料组织草稿；正式安全设施设计专篇须由具备相应资质的设计单位依法编制并审核签署。':'chapter and format requirements as a data draft only. Formal design reports require qualified professionals and approval.',
 '文书类型':'Document type',
 '工业企业现场预检查资料草稿':'Industrial site precheck draft',
 '危化品建设项目安全设施设计专篇资料组织草稿':'Hazardous chemical design-data draft',
 '项目名称':'Project','填写正式建设项目名称':'Enter official project name',
 '企业/建设单位名称':'Company / project owner','单位名称':'Entity name',
 '编制日期':'Prepared on',
 '已核实本项目属于AQ 3066—2025第1章适用的危险化学品建设项目（仅专篇模式）':'I confirm this is a hazardous-chemical project covered by AQ 3066—2025, Chapter 1 (design-data draft only)',
 '项目概况':'Project overview','建设性质、规模、位置、总图、周边条件等':'Project scope, scale, location, layout and surroundings',
 '工艺/危险源/设备摘要':'Process / hazards / equipment',
 '主要工艺、物料、设备及危险源':'Main processes, materials, equipment and hazards',
 '现场证据和事实':'Site evidence and facts','照片编号、图纸编号、现场记录':'Image IDs, drawing IDs and site notes',
 '核实事项与整改建议':'Items to verify and suggested corrective actions',
 '只写建议和待确认事项，避免先下最终结论':'Write proposed checks and actions, not a final compliance ruling',
 'AQ 3066—2025 专篇分章节资料输入（17组，可逐章填写）':'AQ 3066—2025 chapter inputs (17 editable groups)',
 '各章要求来自AQ 3066—2025第6章；资料缺项将在Word中明确标出。填写内容是现场和设计资料，不由系统捏造。':'Based on Chapter 6; missing evidence is marked in Word. The application does not fabricate site or design information.',
 '危化品专篇模式会保留各章内容与缺项状态、附件清单；正式安全设施设计专篇需要由具备相应资质的设计单位编制、签署和提交审查。':'The hazardous-chemical draft preserves sections, missing-data status and annexes. A qualified design organization must prepare, sign and submit the official report.',
 '生成 Word DOCX 草稿':'Generate Word DOCX draft',
 '本地工程与文书工作台 · 所有判断均为预检辅助 · 缺资料不判合规，禁止自动签发文件。':'Local engineering & drafting workbench · Preliminary assistance only · Missing evidence never establishes compliance.',
 '编制专篇依据':'References','建设项目概况':'Project overview',
 '建设项目危险性分析':'Project hazard analysis',
 '两重点一重大安全措施':'Key regulated items and major hazards',
 '工艺系统安全设施':'Process safety measures','总平面布置与防火间距':'Plant layout and fire separation',
 '设备与管道安全':'Equipment and piping','电气安全设计':'Electrical safety design',
 '自控仪表与SIS':'Instrumentation and SIS',
 '电信/报警/通信':'Telecom, alarms and communication',
 '建构筑物设计':'Buildings and structures','其他防范设施':'Other safeguards',
 '事故应急与救援设施':'Emergency response facilities',
 '评价建议措施落实':'Implementation of assessment recommendations',
 'HAZOP/SIL意见落实':'Implementation of HAZOP/SIL recommendations',
 '结论与建议（须专业人员编写）':'Conclusions and recommendations (professional author required)',
 '专篇附件及图纸索引':'Annex and drawing index',
 '填写已确认的设计资料、数据或图纸编号；不适用时说明理由':'Enter verified design facts, data and drawing IDs; explain if not applicable.',
 '防火间距核算输出（非最终法律/消防设计结论）':'Preliminary fire-spacing assessment (not a legal/design approval)',
 '评价项':'Item','核验结果':'Review result','建筑组合':'Building pair',
 '实测防火间距':'Measured separation','所选适用规则及条号':'Applicable rule and clause',
 '尚无经核实适用条款':'No verified applicable provision',
 '基准距离':'Baseline distance','待核定':'To be determined',
 '基准余量':'Baseline margin','未判定':'Not determined',
 '减距审查结果':'Reduction review','检查表拟填内容':'Proposed checklist text',
 '核查官方规范来源':'View official standard source',
 '设备／工艺目录筛查结果':'Equipment/process catalog screening',
 '未命中不代表合规；当前目录只覆盖初批19项，必须复核行业目录、铭牌与工艺。':'No match does not establish compliance. The initial catalog covers only 19 entries. Verify industry catalogs, nameplates and processes.',
 '适用范围/例外':'Scope / exceptions',
 '检索状态':'Search status','查看应急管理部官方目录':'View official ministry catalog',
 '已加入本页待生成的文书资料（未保存到服务器磁盘）':'Added to the pending document (not saved to server disk).',
 '正在按已核定条款进行数值演算……':'Running preliminary calculation against the provided rule…',
 '正在核对已收录的官方设备目录条目……':'Checking indexed official equipment catalog entries…',
 '正在生成可编辑的DOCX资料草稿……':'Creating an editable DOCX draft…',
 'Word草稿已生成。请在桌面版Word中复核所有【待提供】字段和法律来源，再由专业人员审核。':'Word draft created. Review all missing-data markers and legal sources in desktop Word, then obtain professional verification.',
 '本地服务需要访问口令（仅用于本次页面，不会保存到浏览器）':'An access code is required for this local service (this page only; not stored).',
 '未提供本地服务访问口令':'No access code provided',
 '请求失败：HTTP ':'Request failed: HTTP ',
 '待核实':'To verify','需补证据':'Evidence required',
 // Dynamic count and status templates are handled by patterns below.
};
const patterns = [
 [/^（(\d+) 部法规 \/ (\d+) 条条文）$/,'($1 regulations / $2 articles)'],
 [/^模型 · (.+)$/,'Model · $1'],
 [/^自带 · (.+)$/,'BYOK · $1'],
 [/^已保存到本机浏览器 · (.+)$/,'Saved in this browser · $1'],
 [/^(\d+) 份本机记录$/,'$1 local inspection records'],
 [/^已恢复本机检查记录 · (\d+) 张；云端分析需重新授权$/,'Restored $1 local images; reauthorize cloud processing'],
 [/^本机自动保存失败：(.+)$/,'Local save failed: $1'],
 [/^本机持久化失败，请导出 ZIP 备份后再继续。$/,'Local persistence failed. Export a ZIP backup before continuing.'],
 [/^设备离线，未发送模型请求。请联网后手动重试。$/,'Device offline. No model call was made. Retry manually after reconnecting.'],
 [/^场景 A · 工业出入口$/,'Scene A · Entrance'],
 [/^场景 B · 带式输送设备$/,'Scene B · Conveyor'],
 [/^场景 C · 配电设施$/,'Scene C · Electrical room'],
 [/^场景 A · AI 生成$/,'Scene A · AI-generated'],
 [/^场景 B · AI 生成$/,'Scene B · AI-generated'],
 [/^场景 C · AI 生成$/,'Scene C · AI-generated'],
 [/^(\d+) 张图片待分析 · 每张独立发起模型调用$/,'$1 images queued · Each request runs separately'],
 [/^(\d+) 张图片$/,'$1 images'],
 [/^(\d+) 成功 \/ (\d+) 失败 \/ (\d+) 张( · 正在分析)?$/,'$1 done / $2 failed / $3 total'],
 [/^依次分析 (\d+) 张图片$/,'Analyze $1 images in sequence'],
 [/^全部已分析 · 如需重跑请重新选择图片$/,'All complete · Reselect images to rerun'],
 [/^最多一次选择 (\d+) 张，请重新选择。$/,'Select up to $1 images at a time.'],
 [/^图片格式或大小无效：仅支持 JPG \/ PNG \/ WebP，单张最多 8 MB。$/,'Invalid image format or size. JPG/PNG/WebP only, max 8 MB each.'],
 [/^访客上传 · (.+)$/,'Uploaded · $1'],
 [/^匹配 (\d+) 条 · 来自报告引用目录，尚未独立核验$/,'$1 legacy report references · Not independently verified'],
 [/^原文位置：?$/,'Source location:'],
 [/^本机检索接口返回 HTTP (\d+)$/,'Local search returned HTTP $1'],
 [/^条文检索接口返回 HTTP (\d+)$/,'Official article search returned HTTP $1'],
 [/^专业检查进度 (\d+)\/(\d+)$/,'Checklist review $1/$2'],
 [/^正在逐项核查 (\d+) 个专业检查问题$/,'Reviewing $1 checklist questions'],
 [/^正在识别场景和设备$/,'Identifying scene and equipment'],
 [/^正在进行开放式视觉检查$/,'Performing open visual inspection'],
 [/^场景识别完成$/,'Scene classification done'],
 [/^开放式检查完成$/,'Open inspection done'],
 [/^正在查阅参考资料$/,'Searching reference material'],
 [/^检索未完成：(.+)$/,'Search incomplete: $1'],
 [/^配置读取失败：(.+)$/,'Could not read configuration: $1'],
 [/^分析未完成：(.+)$/,'Analysis incomplete: $1'],
 [/^请求失败（HTTP (\d+)）$/,'Request failed (HTTP $1)'],
 [/^有 (\d+) 项检查未完成；错误类别：(.+)。这不代表现场无异常。$/,'$1 checks incomplete; error codes: $2. This does not mean the site is safe.'],
 [/^未匹配到(.+)$/,'No matching $1'],
 [/^段落 (\d+)$/,'Paragraph $1'],
 [/^政府来源条文：(\d+) 条匹配 · 未经人工版本及适用性复核；旧报告引用：(\d+) 项$/,'Official-source clauses: $1 matches (unreviewed); legacy citations: $2'],
 [/^官方来源：(\d+) 部法规、(\d+) 条条文（待人工核验）；预检报告旧目录：(\d+) 项引用$/,'Official sources: $1 documents, $2 clauses (unverified); legacy report references: $3'],
 [/^本次发送至模型的政府来源条文 (\d+) 条；其中 (\d+) 个检查项得到RAG引用候选。另有旧报告标题线索 (\d+) 项。全部需人工核验版本和适用性，不能据此直接认定违法。$/,'$1 official-source clauses sent; $2 checks with tentative RAG citations; $3 legacy report references. All require professional review of validity and applicability.'],
 [/^源文位置：(.+)$/,'Source location: $1'],
];
let language = 'zh';
try {
  const requested = new URLSearchParams(window.location.search).get('lang');
  const saved = window.localStorage.getItem('ehs-ui-lang');
  language = (requested === 'en' || requested === 'zh') ? requested : (saved === 'en' ? 'en' : 'zh');
} catch { language = 'zh'; }
const textCache = new WeakMap(), attributeCache = new WeakMap();
const ATTRS=['placeholder','title','aria-label','alt'];
function translateText(value) {
  if (typeof value !== 'string') return value;
  const key=value.trim();
  if(!key) return value;
  let en=translations[key];
  if(en===undefined) {
    for(const [re,template] of patterns) if(re.test(key)) {en=key.replace(re,template);break;}
  }
  if(en===undefined)return value;
  const left=value.match(/^\s*/)?.[0]||'';
  const right=value.match(/\s*$/)?.[0]||'';
  return left+en+right;
}
function processText(node) {
  if(node.parentElement?.closest('script,style,textarea,[data-i18n-skip]'))return;
  const current=node.nodeValue||'';
  let state=textCache.get(node);
  if(!state || (current!==state.zh && current!==state.en)){
    state={zh:current,en:translateText(current)};
    textCache.set(node,state);
  }
  const next=language==='en'?state.en:state.zh;
  if(current!==next)node.nodeValue=next;
  // Preserve form submission semantics when an <option> uses its text as value.
  const option=node.parentElement;
  if(option?.tagName==='OPTION'&&!option.hasAttribute('value')&&state.zh.trim())option.value=state.zh.trim();
}
function processElement(el) {
  if(!(el instanceof Element)||el.matches('script,style,[data-i18n-skip]'))return;
  const stored=attributeCache.get(el)||{};
  for(const key of ATTRS)if(el.hasAttribute(key)){
    const current=el.getAttribute(key)||'';
    let state=stored[key];
    if(!state||(current!==state.zh&&current!==state.en))state={zh:current,en:translateText(current)};
    stored[key]=state;
    const next=language==='en'?state.en:state.zh;
    if(current!==next)el.setAttribute(key,next);
  }
  attributeCache.set(el,stored);
}
function walk(root) {
  if(!root)return;
  if(root.nodeType===Node.TEXT_NODE){processText(root);return;}
  if(root.nodeType!==Node.ELEMENT_NODE && root.nodeType!==Node.DOCUMENT_NODE)return;
  if(root.nodeType===Node.ELEMENT_NODE)processElement(root);
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_ELEMENT|NodeFilter.SHOW_TEXT);
  while(walker.nextNode()){
    if(walker.currentNode.nodeType===Node.TEXT_NODE)processText(walker.currentNode);
    else processElement(walker.currentNode);
  }
}
function updateButtons() {
  document.documentElement.lang=language==='en'?'en':'zh-CN';
  for(const button of document.querySelectorAll('[data-language]')){
    const active=button.dataset.language===language;
    button.classList.toggle('active',active);
    button.setAttribute('aria-pressed',String(active));
  }
}
function setLanguage(next) {
  if(next!=='zh'&&next!=='en')return;
  language=next;
  try{localStorage.setItem('ehs-ui-lang',next)}catch{}
  updateButtons();walk(document.body);
  if(document.title)document.title=language==='en'
    ?(location.pathname==='/workbench'?'EHS Engineering & Documents':'EHS Inspector Agent · Visual Safety Inspection')
    :(location.pathname==='/workbench'?'EHS 工程核算与规范文书工作台 · v0.5.1':'EHS Inspector Agent｜工业现场智能检查演示');
  window.dispatchEvent(new CustomEvent('ehs-language-changed',{detail:{language}}));
}
function init() {
  for(const button of document.querySelectorAll('[data-language]')){
    button.addEventListener('click',()=>setLanguage(button.dataset.language));
  }
  updateButtons();walk(document.body);
  const observer=new MutationObserver(records=>{
    for(const record of records){
      if(record.type==='characterData')processText(record.target);
      else if(record.type==='attributes')processElement(record.target);
      else for(const node of record.addedNodes||[])walk(node);
    }
  });
  observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:ATTRS});
  setLanguage(language);
}
window.EHSI18n=Object.freeze({
  getLanguage:()=>language,
  setLanguage,
  translate:translateText,
  refresh:()=>walk(document.body),
});
document.addEventListener('DOMContentLoaded',init);
})();