// Packaged data only. Each injection runs in the extension's isolated world.
const glossary = [{"label":"List Price","aliases":["List price (unit)","Catalog price","标价","目录价","牌价"],"en":"Reference price before discounts. Check the currency, unit and effective date when comparing quotes.","zh":"折扣前的参考价格。对比报价时，核对币种、计价单位和生效日期。","group":"Pricing"},{"label":"Channel Price","aliases":["Channel Unit Price","渠道价","渠道价格"],"en":"Price quoted for a sales channel. Check which partner and channel the quote covers.","zh":"面向某一销售渠道的报价。核对报价对应的合作伙伴和渠道。","group":"Pricing"},{"label":"Discount rate","aliases":["Discount %","Discount (%)","Discount percentage","Discount off list","标价折扣率","目录价折扣率"],"en":"Discount from list price. At 20% off a list price of 100, the price after this discount is 80.","zh":"相对标价减免的比例。标价为 100，减免 20% 后的价格为 80，即八折。","group":"Pricing"},{"label":"Minimum Margin","aliases":["Min Margin","Min. Margin","Minimum Margin %","最低毛利率","最低利润率"],"en":"Lowest margin specified for this pricing context. Check which costs and selling price enter the calculation.","zh":"当前定价条件下规定的毛利率下限。核对计算所用的成本和售价。","group":"Pricing"},{"label":"Cost","aliases":["Unit Cost","成本","单位成本"],"en":"Cost used to price a line. Check its source, date and unit before investigating a margin difference.","zh":"报价行采用的成本。排查毛利差异前，先核对成本来源、日期和单位。","group":"Pricing"},{"label":"Price Band","aliases":["Pricing Band","价格区间","价格带","价格档位"],"en":"A range or tier used in pricing. Check the band limits and which value determines the tier.","zh":"定价时使用的区间或档位。核对分档依据和区间边界。","group":"Pricing"},{"label":"Pricing Date","aliases":["Rate date","Price Date","定价日期","计价日期"],"en":"Date used to select applicable pricing. It may differ from the date the quote was created.","zh":"用于确定适用价格的日期，可能与报价创建日期不同。","group":"Pricing"},{"label":"Sales Org","aliases":["Sales Organization","Sales Organisation","Sales Org.","销售组织"],"en":"Organizational unit responsible for the sale. Compare its code across records when checking prices.","zh":"负责这笔销售业务的组织单位。核价时，对比各记录中的销售组织代码。","group":"Pricing"},{"label":"Sales Office","aliases":["销售办事处","销售办公室"],"en":"Sales office assigned to the transaction. Check its code separately from the sales organization.","zh":"这笔交易所属的销售办事处。分别核对办事处代码和销售组织代码。","group":"Pricing"},{"label":"Quantity","aliases":["Qty","Order quantity","数量","订购数量"],"en":"Number of units requested. Confirm whether the unit means one item, a pack or a full rental day.","zh":"订购的单位数量。请核对单位是单件、整包还是整天的租期。","group":"Pricing"},{"label":"Product code","aliases":["Item code","Product ID","商品编码","产品编号"],"en":"A catalog identifier for a product. Compare variants and pack sizes when codes differ.","zh":"商品目录中的产品标识。编码不一致时，先核对规格和包装数量。","group":"Pricing"},{"label":"Unit of measure","aliases":["Unit","UOM","Sales unit","计量单位","销售单位","单位"],"en":"The amount represented by one unit. Convert both lines to the same unit before comparing prices.","zh":"每个计价单位所代表的数量。比较价格前，请先统一计量单位。","group":"Pricing"},{"label":"Component","aliases":["组件","部件"],"en":"One part of an assembled item or bundle. Check whether the parent price includes it.","zh":"组合商品或套装中的一项。请核对总价是否已包括该部件。","group":"Pricing"},{"label":"BOM","aliases":["Bill of Materials","物料清单","用料清单"],"en":"A list of parts and quantities for a product. Compare the same configuration and revision.","zh":"列出产品所需部件及数量的清单。对比时要确认配置和版本一致。","group":"Pricing"},{"label":"Currency","aliases":["币种"],"en":"The money unit of an amount. Confirm both currency codes and the conversion date before comparing amounts.","zh":"金额所用的货币。比较金额前，请确认币种代码和汇率换算日期。","group":"Pricing"},{"label":"Validity window","aliases":["Effective period","生效期间","有效期"],"en":"The period when an offer applies. Check the start, end and time zone, including whether the end date counts.","zh":"报价适用的时间范围。请核对起止日期、时区以及结束日是否在内。","group":"Pricing"},{"label":"Promotional price","aliases":["Promotion price","Promo price","促销价","活动价"],"en":"The price offered under a promotion. Confirm the applicable sales channels, dates and other conditions.","zh":"活动期间提供的优惠价格。请确认适用渠道、日期和其他条件。","group":"Pricing"},{"label":"Discount amount","aliases":["折扣金额","优惠金额"],"en":"The amount deducted from the regular price. Check whether it applies to each unit or the entire order.","zh":"从原价中扣减的金额。请确认优惠适用于每件商品还是整笔订单。","group":"Pricing"},{"label":"Tax rate","aliases":["税率","适用税率"],"en":"The percentage used to calculate tax. Check which items are taxable and whether the displayed amount includes tax.","zh":"计算税额的比例。请核对哪些项目应税，以及显示金额是否含税。","group":"Pricing"},{"label":"Price list","aliases":["价目表","价格清单"],"en":"A set of prices for a particular market or customer group. Match the active version to the quote.","zh":"适用于特定市场或客户群的价格清单。请核对报价采用的版本。","group":"Pricing"},{"label":"Quote number","aliases":["报价单号"],"en":"Identifies a quote. Check its revision separately when comparing a screen with an export.","zh":"报价单的识别号码。对比界面与导出记录时，还需核对版本。","group":"Pricing"},{"label":"Subtotal","aliases":["Line subtotal","小计","行小计"],"en":"An intermediate amount for a line or group. Check which charges and discounts are included.","zh":"单行或一组项目的中间合计。请核对已计入的费用和折扣。","group":"Pricing"},{"label":"Delivery charge","aliases":["运费","配送费"],"en":"The amount charged for shipping. Check whether a free delivery rule uses the amount before or after coupons.","zh":"商品配送费用。请核对免运费门槛按用券前还是用券后的金额计算。","group":"Pricing"},{"label":"Bundle","aliases":["套装","组合商品"],"en":"A group of items sold together. Reconcile the total without adding the same component twice.","zh":"一组共同出售的商品。核对总额时请避免重复计算组件。","group":"Pricing"},{"label":"Issue key","aliases":["Ticket key","Issue ID","工单编号","问题编号","工单号"],"en":"The project code and number identifying an issue. Use the full key when linking related records.","zh":"由项目代码和编号组成的工单标识。关联记录时请使用完整编号。","group":"Jira"},{"label":"Assignee","aliases":["Assigned to","Assigned user","经办人","处理人","受理人"],"en":"The person currently assigned to the issue. This field alone cannot establish who owns the service.","zh":"当前负责处理工单的人。仅凭分配记录无法确定服务负责人。","group":"Jira"},{"label":"Priority","aliases":["Issue priority","Ticket priority","优先级","工单优先级","处理优先级"],"en":"How urgently the issue should be handled. Check the project definitions before comparing priorities across teams.","zh":"工单需要处理的紧急程度。跨团队比较优先级前，请核对项目定义。","group":"Jira"},{"label":"Cause Code","aliases":["原因代码","原因编码","原因码"],"en":"A category for the cause of an issue. Match the code to the confirmed cause and the project’s definitions.","zh":"对问题原因进行分类的代码。根据已确认的原因和项目中的分类定义选择。","group":"Jira"},{"label":"Resolution","aliases":["解决结果","解决情况","解决方案"],"en":"The recorded outcome of a Jira issue. Read the closing notes to see what changed and how it was verified.","zh":"Jira 工单记录的处理结果。可从结单说明中查看具体变更和验证方式。","group":"Jira"},{"label":"Root Cause","aliases":["根本原因","根因"],"en":"The underlying reason the issue occurred. Look for evidence that explains the symptom and rules out other likely causes.","zh":"引发问题的根本原因。查找能解释现象并排除其他可能原因的证据。","group":"Jira"},{"label":"Reporter","aliases":["报告人","提报人"],"en":"The person recorded as reporting the issue. They may be acting for someone else.","zh":"工单记录中的提报人，可能代表其他人提交问题。","group":"Jira"},{"label":"Affected version","aliases":["Affects versions","受影响版本"],"en":"A release in which the issue was observed. Verify the exact build before attempting to reproduce it.","zh":"发现问题的软件版本。复现前请核对具体构建版本。","group":"Jira"},{"label":"Fix version","aliases":["Fix versions","修复版本"],"en":"The release associated with a fix. Check deployment records before telling users a fix is live.","zh":"与修复关联的版本。告知用户修复已上线前，请先核对部署记录。","group":"Jira"},{"label":"Environment","aliases":["运行环境","环境"],"en":"Where the issue was observed, such as a test system or a production instance. Match settings and data before comparing results.","zh":"发现问题的环境，例如测试系统或生产实例。比较结果前请确认设置和数据是否一致。","group":"Jira"},{"label":"Labels","aliases":["标签","工单标签"],"en":"Searchable terms attached to an issue. Check project conventions and use a specific term when available.","zh":"便于检索工单的关键词。请参考项目惯例，尽量选择具体的词。","group":"Jira"},{"label":"Issue type","aliases":["工单类型","问题类型"],"en":"The kind of work requested, such as investigating a fault or adding a feature. Available types vary by project.","zh":"请求工作的类别，例如排查故障或新增功能。可用类型因项目而异。","group":"Jira"},{"label":"Linked issues","aliases":["关联工单","关联问题"],"en":"Other issues related to this one. Check the link direction before deciding whether one blocks another.","zh":"与当前工单关联的其他工单。判断阻塞关系前，请先查看关联方向。","group":"Jira"},{"label":"Summary","aliases":["工单摘要","摘要"],"en":"A short title describing the issue. Read the full description and supporting evidence before deciding the cause.","zh":"简述问题的工单标题。判断原因前，请阅读完整描述和相关证据。","group":"Jira"},{"label":"Workaround","aliases":["临时方案","变通办法"],"en":"A temporary way to continue work while a fault remains. Record its constraints and when it can be retired.","zh":"故障尚未修复时可使用的临时办法。请记录适用限制和停用条件。","group":"Jira"},{"label":"Reproduction steps","aliases":["复现步骤","重现步骤"],"en":"The sequence that produced the problem. Include the starting state, the action, the expected result and the observed result.","zh":"重现问题所需的操作流程。请记录初始状态、操作、预期结果和实际结果。","group":"Jira"},{"label":"Silence Radar","aliases":["静默雷达","静默监测","沉默雷达"],"en":"Checks for an unexpected zero on a reporting day. Compare individual countries and categories even when the total looks typical.","zh":"检查报告日是否出现异常零值。即使总量看似正常，也应分别查看各国家和类别的数据。","group":"Radar"},{"label":"Baseline","aliases":["基线","基准值"],"en":"Typical activity on the same weekday in prior weeks. The median count shows the middle of the comparable daily counts.","zh":"过去几周同一星期几的典型活动量，以可比日期的日计数中位数表示。","group":"Radar"},{"label":"Observed","aliases":["Observed count","观测值","实测值","实际数量"],"en":"Count for the selected reporting day. Check whether a zero was reported or inferred from a declared complete export.","zh":"所选报告日的计数。如果为零，核对该值是明确上报的，还是根据完整导出声明推定的。","group":"Radar"},{"label":"Silent","aliases":["静默","无活动"],"en":"The count is zero on a day that usually has activity. Check data coverage and the cause of the gap before declaring an incident.","zh":"通常有活动的日期出现零计数。认定为事件前，请核对数据是否完整并排查原因。","group":"Radar"},{"label":"No data","aliases":["暂无数据","无数据"],"en":"No usable records are available for this view. Check the date and filters before treating missing records as zero activity.","zh":"当前视图没有可用记录。请先核对日期和筛选条件，避免将缺失记录误判为零活动。","group":"Radar"},{"label":"Incomplete","aliases":["数据不完整","不完整"],"en":"Only part of the expected data is available. Identify missing periods or records before drawing conclusions.","zh":"仅有部分预期数据。得出结论前，先确认缺失的时段或记录。","group":"Radar"},{"label":"Maintenance","aliases":["Maintenance window","维护","维护时段"],"en":"Planned work may interrupt activity or data collection. Compare the gap with the scheduled maintenance window.","zh":"计划维护可能影响业务活动或数据采集。请将空白时段与维护时间对照。","group":"Radar"},{"label":"Holiday","aliases":["节假日","假日"],"en":"A holiday may change normal activity. Check the calendar for the affected region and date.","zh":"节假日可能影响正常活动量。请核对相关地区和日期的日历。","group":"Radar"},{"label":"Comparable days","aliases":["可比日期","可比天数","可比日"],"en":"Days with complete data for the same weekday in the previous eight weeks. For a Monday, only earlier Mondays count.","zh":"过去八周中数据完整且与报告日为同一星期几的日期。例如，周一只与此前的周一对比。","group":"Radar"},{"label":"Feed","aliases":["Data feed","数据源","数据流"],"en":"The stream of records being monitored. Check which source it represents and when it last supplied data.","zh":"正在监测的数据流。核对数据来源及上次提供数据的时间。","group":"Radar"},{"label":"Last activity","aliases":["Last activity date","最近活动","上次活动日期","最近活动日期"],"en":"The latest day up to the reporting date with complete data and a positive count. A blank means no such day was found in the data.","zh":"截至报告日，数据完整且计数大于零的最近一天。若为空，表示数据中没有符合条件的日期。","group":"Radar"},{"label":"Low evidence","aliases":["low_evidence","证据不足","历史数据不足"],"en":"Too few comparable days have complete data, or the latest usable day is too old. Check recent weeks for missing records.","zh":"数据完整的可比日期太少，或可用数据距今太久。请检查近几周是否缺少记录。","group":"Radar"},{"label":"Irregular","aliases":["不规律","活动不规律"],"en":"Activity is infrequent or typically low on this weekday. A zero alone gives little reason to suspect a disruption.","zh":"过去同一星期几的活动不频繁或通常数量很低。仅凭零计数很难判断业务是否中断。","group":"Radar"},{"label":"Unknown","aliases":["未知","无法判断"],"en":"Data for the reporting day is missing, pending or incomplete. Check coverage before interpreting the count.","zh":"报告日数据缺失、待确认或不完整。解读计数前，请先核对数据覆盖情况。","group":"Radar"},{"label":"Paused","aliases":["已暂停","暂停","计划暂停"],"en":"A holiday or planned maintenance pauses the check. Confirm the dates and which records the pause covers.","zh":"因节假日或计划维护暂停检查。请确认暂停日期及适用范围。","group":"Radar"},{"label":"Normal","aliases":["正常","有活动"],"en":"Activity was recorded. This check detects silence only, so unusually low or high volumes can still appear normal.","zh":"已记录到活动。此检查仅判断是否静默，因此异常偏低或偏高的数量仍可能显示为正常。","group":"Radar"},{"label":"Expected","aliases":["Expected count","预期值","预期数量"],"en":"Typical count for a comparable day, based on past activity. Actual counts can differ even when the feed is working.","zh":"根据历史活动量得出的可比日典型计数。即使数据流正常，实际数量也可能有所不同。","group":"Radar"},{"label":"Status","aliases":["状态","监测状态"],"en":"The result of the silence check for the selected day and group. Read the reason to see which data supports it.","zh":"所选日期和分组的静默检查结果。查看判定原因，了解其数据依据。","group":"Radar"},{"label":"Category","aliases":["类别","分类","品类"],"en":"A grouping such as laptops or monitors. Compare each category separately because a total can hide a missing group.","zh":"用于分组的类别，例如笔记本电脑或显示器。请逐类对比，总量可能掩盖某一类别的数据缺失。","group":"Radar"},{"label":"Country","aliases":["国家","国家或地区","国家/地区"],"en":"The country attached to the records. Compare the same country across days and check its local holiday calendar.","zh":"记录所属的国家或地区。请对比同一国家或地区不同日期的数据，并核对当地节假日。","group":"Radar"},{"label":"Evidence","aliases":["证据","依据"],"en":"An observation or record that helps test an explanation. Identify the source and what it shows.","zh":"用于验证某种解释的观察结果或记录。请说明来源及其能证明的事实。","group":"Drill"},{"label":"Diagnosis","aliases":["诊断","问题诊断"],"en":"An explanation of the issue based on the available evidence. State what remains uncertain.","zh":"根据现有证据对问题作出的解释。请说明尚未确定的部分。","group":"Drill"},{"label":"Prediction","aliases":["预测","预期结果"],"en":"What should be observed if the explanation is correct. State a result that can be checked.","zh":"如果解释成立，应该观察到的现象。请提出可以核实的结果。","group":"Drill"},{"label":"Prevention","aliases":["预防","预防措施"],"en":"A change intended to reduce the chance of the same issue recurring. Explain how to check whether it works.","zh":"降低同类问题再次发生概率的措施。请说明如何验证效果。","group":"Drill"},{"label":"Regression test","aliases":["Regression testing","回归测试"],"en":"A repeatable check that a fix still works after later changes. Include the original conditions and expected result.","zh":"用于确认后续变更未导致原问题复发的可重复测试。请列出原始条件和预期结果。","group":"Drill"},{"label":"SOP","aliases":["Standard Operating Procedure","标准操作规程","标准作业程序","标准操作流程"],"en":"Standard operating procedure. Check the applicable version, required inputs and decision points for this case.","zh":"标准操作规程。请核对适用于当前案例的版本、所需输入和决策点。","group":"Drill"}];

function guide(entries, requested) {
  const key = "__fireDrillX_labelGuide_v1";
  const main = window === window.top;
  if (requested !== null && main) return;
  const previous = globalThis[key];
  const enabled = requested === null ? !previous?.enabled : requested;
  previous?.destroy();
  if (!main && !enabled) {
    delete globalThis[key];
    return false;
  }

  const host = document.createElement("div");
  host.style.cssText = "all:initial!important;position:fixed!important;z-index:2147483647!important;inset:0!important;pointer-events:none!important;display:block!important;";
  const root = host.attachShadow({mode: "closed"});
  const style = document.createElement("style");
  style.textContent = `
    .fd { box-sizing:border-box; position:fixed; margin:0; pointer-events:none;
      background:#10263a; color:#f8fbff; font:14px/1.45 system-ui,"Microsoft YaHei",sans-serif;
      border:1px solid #466076; border-radius:12px; box-shadow:0 8px 26px #081d3733;
      text-align:left; direction:ltr; overflow-wrap:anywhere; }
    .note { top:12px; right:12px; max-width:calc(100vw - 24px); padding:8px 12px; font-size:12px; }
    .card { width:min(310px,calc(100vw - 20px)); max-height:calc(100vh - 20px);
      overflow:hidden; padding:13px 15px 14px; }
    .brand { color:#93e5d8; font-size:11px; font-weight:700; letter-spacing:.09em; }
    .name { font-size:16px; font-weight:700; margin:4px 0; }
    .zh { color:#d7e8f7; border-top:1px solid #40566a; margin-top:8px; padding-top:8px; }
    [hidden] { display:none; }
    @media (forced-colors:active) { .fd { border:2px solid CanvasText; } }
  `;
  root.append(style);
  const make = (parent, css, txt = "") => {
    const node = document.createElement("div");
    node.className = css;
    node.textContent = txt;
    parent.append(node);
    return node;
  };
  document.documentElement.append(host);
  const abort = new AbortController();
  let pending, bannerTimer, banner, card, active, observer;
  const destroy = () => {
    clearTimeout(pending);
    clearTimeout(bannerTimer);
    observer?.disconnect();
    abort.abort();
    host.remove();
    delete globalThis[key];
  };
  globalThis[key] = {enabled, destroy};
  if (main) {
    banner = make(root, "fd note");
    banner.setAttribute("role", "status");
    banner.textContent = enabled ? "FireDrill X   ·   On / 已开启" : "FireDrill X   ·   Off / 已关闭";
    bannerTimer = setTimeout(() => enabled ? banner.remove() : destroy(), 1600);
  }
  if (!enabled) return false;

  const normalize = text => text.normalize("NFKC").trim().toLowerCase()
    .replace(/\s+/gu, " ").replace(/[\s:*＊]+$/gu, "");
  const terms = new Map();
  for (const entry of entries) {
    for (const s of entry.aliases || []) {
      if (normalize(s) && !terms.has(normalize(s))) terms.set(normalize(s), entry);
    }
  }
  for (const entry of entries) terms.set(normalize(entry.label), entry);
  const maxLength = Math.max(...Array.from(terms.keys(), s => s.length)) + 16;
  const excluded = [
    "input", "textarea", "select", "option", "output", "script", "style", "template",
    "noscript", "[contenteditable]", "[hidden]", "[inert]", '[aria-hidden="true"]',
    '[role="textbox"]', '[role="searchbox"]', '[role="combobox"]', '[role="spinbutton"]'
  ].join(",");
  const visible = node => {
    if (node.checkVisibility) return node.checkVisibility({checkOpacity:true, checkVisibilityCSS:true});
    const css = getComputedStyle(node);
    return css.visibility === "visible" && css.opacity !== "0" && node.getClientRects().length > 0;
  };

  // Inspect only a few short text nodes under the pointed or focused label.
  // Do not consult values, attributes containing data, or a page-wide text index.
  function lookup(origin) {
    if (!(origin instanceof Element) || origin.closest(excluded) || origin.isContentEditable || !visible(origin)) return;
    for (let el = origin, level = 0; el && level < 4; el = el.parentElement, level++) {
      if (el === document.body || el === document.documentElement || el.childNodes.length > 14) break;
      if (!visible(el)) continue;
      let text = "", budget = 22;
      function collect(node) {
        if (--budget < 0) return false;
        if (node.nodeType === Node.TEXT_NODE) {
          if (text.length + node.length > maxLength) return false;
          text += node.data;
        } else if (node.nodeType === Node.ELEMENT_NODE) {
          if (node.matches(excluded) || node.isContentEditable || !visible(node)) return true;
          for (const child of node.childNodes) if (!collect(child)) return false;
        }
        return true;
      }
      if (!collect(el)) break;
      const entry = terms.get(normalize(text));
      if (entry) return {el, entry};
      if (el.matches("button,a,label,th,td,li,[role=button]")) break;
    }
  }
  card = make(root, "fd card");
  card.hidden = true;
  card.setAttribute("role", "tooltip");
  card.setAttribute("aria-live", "polite");
  card.setAttribute("aria-atomic", "true");
  make(card, "brand", "FIREDRILL X   /   EN · 中文");
  const name = make(card, "name"), en = make(card, "en"), zh = make(card, "zh");
  en.lang = "en";
  zh.lang = "zh-Hans";
  function hide() {
    clearTimeout(pending);
    observer?.disconnect();
    active = null;
    card.hidden = true;
  }
  observer = new MutationObserver(hide);
  function show(origin) {
    const match = lookup(origin);
    if (!match || !origin.isConnected) return hide();
    const {el, entry} = match;
    const r = el.getBoundingClientRect();
    const width = document.documentElement.clientWidth, height = document.documentElement.clientHeight;
    if (!r.width || !r.height || r.right < 0 || r.bottom < 0 || r.top > height || r.left > width) return hide();
    active = el;
    banner?.remove();
    name.textContent = entry.label;
    en.textContent = entry.en;
    zh.textContent = entry.zh;
    card.hidden = false;
    const w = card.offsetWidth, h = card.offsetHeight;
    const x = Math.max(10, Math.min(r.left, width - w - 10));
    const y = r.bottom + h + 18 <= height ? r.bottom + 8 : r.top - h - 8;
    card.style.left = x + "px";
    card.style.top = Math.max(10, Math.min(y, height - h - 10)) + "px";
    if (el.parentElement) observer.observe(el.parentElement, {childList:true});
    observer.observe(el, {subtree:true, childList:true, characterData:true, attributes:true,
      attributeFilter:["hidden", "inert", "aria-hidden", "contenteditable"]});
  }
  const listen = (target, type, fn) => target.addEventListener(type, fn,
    {capture:true, passive:true, signal:abort.signal});
  listen(document, "pointerover", event => {
    if (event.pointerType === "touch") return;
    if (event.target instanceof Element && event.target.closest(excluded)) return hide();
    if (active?.contains(event.target)) return;
    hide();
    const origin = event.target;
    pending = setTimeout(() => show(origin), 115);
  });
  listen(document, "pointerout", event => {
    if (!(event.relatedTarget instanceof Node) || !active?.contains(event.relatedTarget)) hide();
  });
  listen(document, "focusin", event => { hide(); show(event.target); });
  listen(document, "focusout", hide);
  listen(document, "keydown", event => { if (event.key === "Escape") { hide(); banner?.remove(); } });
  listen(document, "pointerdown", hide);
  listen(document, "scroll", hide);
  listen(window, "resize", hide);
  listen(window, "blur", hide);
  listen(window, "pagehide", destroy);
  return true;
}

const busy = new Set();
async function toggle(tab) {
  const tabId = tab.id;
  if (!Number.isInteger(tabId) || busy.has(tabId)) return;
  busy.add(tabId);
  try {
    const [main] = await chrome.scripting.executeScript({
      target: {tabId}, func: guide, args: [glossary, null]
    });
    if (typeof main?.result !== "boolean") throw new Error("Unavailable");
    // Chrome determines which existing frames are accessible under activeTab.
    // A denied frame must never prevent the main document from working.
    try {
      await chrome.scripting.executeScript({
        target: {tabId, allFrames:true}, func: guide, args: [glossary, main.result]
      });
    } catch { /* Restricted embedded content remains untouched. */ }
    await chrome.action.setBadgeText({tabId, text:""});
  } catch {
    await chrome.action.setBadgeText({tabId, text:"!"}).catch(() => {});
  } finally {
    busy.delete(tabId);
  }
}
chrome.action.onClicked.addListener(toggle);
