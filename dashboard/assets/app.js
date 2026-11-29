"use strict";

const $ = (id) => document.getElementById(id);
const state = {employee: "", month: "", top: 3, page: 1, sort: "date_desc",
  dataset: new URLSearchParams(location.search).get("dataset_split") || "", dashboard: null, sequence: 0, caseSequence: 0};
const outcomes = {application_agreed: "Заявка согласована", declined: "Отказ", deferred: "Решение отложено", unknown: "Исход неизвестен"};
const tones = {positive: "Позитивная", neutral: "Нейтральная", negative: "Негативная", unclear: "Неясная"};
const statuses = {met: "Выполнен", not_met: "Не выполнен", not_applicable: "Неприменим", insufficient_data: "Недостаточно данных"};
const titles = {needs_discovery: "Выявление потребностей", price_transparency: "Полный первый платёж", equipment_explanation: "Оборудование",
  objection_handling: "Работа с возражением", next_step: "Следующий шаг", accurate_promises: "Подтверждённость обещаний"};
const num = (n) => n == null ? "—" : new Intl.NumberFormat("ru-RU").format(n);
const pct = (n) => n == null ? "—" : `${new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 1}).format(n * 100)}%`;
const delta = (n) => n == null ? "Нет сравнения" : `${n > 0 ? "+" : ""}${new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 1}).format(n)} п.п.`;
const monthLabel = (m, short = false) => m ? new Intl.DateTimeFormat("ru-RU", {month: short ? "short" : "long", year: "numeric", timeZone: "UTC"}).format(new Date(`${m}-01T00:00:00Z`)) : "Нет периода";
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text != null) node.textContent = String(text);
  return node;
}
async function api(path, extra = {}) {
  const params = new URLSearchParams();
  const all = {dataset_split: state.dataset, ...extra};
  Object.entries(all).forEach(([k, v]) => {if (v !== "" && v != null) params.set(k, v);});
  const response = await fetch(path + (params.size ? `?${params}` : ""), {headers: {Accept: "application/json"}});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}
function options(select, values, current, placeholder) {
  select.replaceChildren();
  if (!values.length) select.append(el("option", null, placeholder));
  values.forEach(({value, label}) => {
    const option = el("option", null, label); option.value = value; select.append(option);
  });
  if (values.some(v => v.value === current)) select.value = current;
  select.disabled = !values.length;
  return values.length ? select.value : "";
}
async function boot() {
  try {
    state.page = 1;
    const filters = await api("/api/filters");
    const employees = filters.employees.map(e => ({value: e.id, label: e.name}));
    if (employees.length) employees.unshift({value: "", label: "Все сотрудники"});
    state.employee = options($("employee"), employees, state.employee, "Нет сотрудников");
    state.month = options($("month"), [...filters.months].reverse().map(m => ({value: m, label: monthLabel(m)})), state.month, "Нет периодов");
    $("empty-state").hidden = filters.conversation_count > 0;
    await refresh();
  } catch (_) {showError();}
}
function showError() {
  $("signal-pulse").dataset.state = "error";
  $("service-error").hidden = false;
  $("service-error").textContent = "Не удалось получить данные. Проверьте, что сервис запущен, и обновите страницу.";
  $("scope").textContent = "Сервис недоступен";
}
async function refresh() {
  const sequence = ++state.sequence;
  $("signal-pulse").dataset.state = "loading";
  $("previous-page").disabled = true; $("next-page").disabled = true;
  const common = {employee_id: state.employee, month: state.month};
  try {
    const [data, calls] = await Promise.all([
      api("/api/dashboard", {...common, top: state.top}),
      api("/api/conversations", {...common, sort: state.sort, page: state.page, page_size: 20}),
    ]);
    if (sequence !== state.sequence) return;
    state.dashboard = data;
    $("service-error").hidden = true;
    renderDashboard(data); renderJournal(calls); renderCharts();
    $("signal-pulse").dataset.state = "ready";
  } catch (_) {if (sequence === state.sequence) showError();}
}
function renderDashboard(data) {
  const s = data.summary, before = data.previous_summary;
  $("employee-name").textContent = state.employee ? $("employee").selectedOptions[0].textContent : "Общий обзор";
  $("overview-label").textContent = state.employee ? "СОТРУДНИК / ЛИЧНЫЙ ОБЗОР" : "КОМАНДА / ОБЩИЙ ОБЗОР";
  $("scope").textContent = `${state.employee ? $("employee").selectedOptions[0].textContent : "Все сотрудники"} · ${monthLabel(data.month)}`;
  $("improve-label").textContent = state.employee ? "ИНДИВИДУАЛЬНЫЙ ПЛАН РАЗВИТИЯ" : "НАПРАВЛЕНИЯ РАЗВИТИЯ КОМАНДЫ";
  $("improve-description").textContent = state.employee ? "Повторяющиеся замечания в консультациях сотрудника." : "Повторяющиеся замечания в консультациях всех сотрудников.";
  $("good-label").textContent = state.employee ? "СИЛЬНЫЕ СТОРОНЫ СОТРУДНИКА" : "СИЛЬНЫЕ СТОРОНЫ КОМАНДЫ";
  $("coverage").textContent = `Рассчитано по ${num(s.included_conversations)} из ${num(s.total_conversations)} разговоров`;
  $("data-label").textContent = state.dataset === "evaluation_candidate" ? "Учебный оценочный набор" : data.is_synthetic ? "Учебные данные" : s.total_conversations ? "Результаты анализа" : "Нет загруженных разговоров";
  $("comparison").textContent = data.previous_month ? `Изменение к ${monthLabel(data.previous_month)}` : "Нет периода для сравнения";
  for (const [prefix, key] of Object.entries({application: "application_agreed", declined: "declined", deferred: "deferred", unknown: "unknown"})) {
    $(`${prefix}-count`).textContent = s.included_conversations ? num(s.outcomes[key]) : "—";
    $(`${prefix}-rate`).textContent = s.included_conversations ? `${pct(s.outcome_rates[key])} разобранных диалогов` : "Нет результатов";
    if ($(`${prefix}-change`)) {
      const current = s.outcome_rates[key], old = before.outcome_rates[key];
      $(`${prefix}-change`).textContent = delta(current != null && old != null ? (current-old)*100 : null);
    }
  }
  $("tones").replaceChildren();
  Object.entries(tones).forEach(([key, name]) => {
    const rate = s.sentiment_rates[key], count = s.sentiment_end[key];
    const color = `var(--sp-${{positive:"green", neutral:"neutral", negative:"red", unclear:"unclear"}[key]})`;
    const card = el("article", "sp-tone-card");
    const ring = svg("svg", {viewBox:"0 0 100 100",role:"img","aria-label":`${name}: ${pct(rate)}, ${num(count)} из ${num(s.included_conversations)} разговоров`});
    ring.append(svg("circle", {cx:50,cy:50,r:40,fill:"none",stroke:"var(--sp-line)","stroke-width":8}));
    if (rate > 0) ring.append(svg("circle", {cx:50,cy:50,r:40,fill:"none",stroke:color,"stroke-width":8,pathLength:100,
      "stroke-dasharray":`${Math.max(0, Math.min(100, rate*100))} 100`,"stroke-linecap":"round",transform:"rotate(-90 50 50)"}));
    ring.append(svg("text", {x:50,y:52,"text-anchor":"middle","dominant-baseline":"middle",fill:"var(--sp-ink)","font-size":19,"font-weight":600},pct(rate)));
    card.append(ring, el("b", null, name), el("small", null, s.included_conversations ? `${num(count)} из ${num(s.included_conversations)}` : "Нет данных"));
    $("tones").append(card);
  });
  $("quality-note").textContent = `${s.without_current_analysis ? `Без актуального разбора: ${num(s.without_current_analysis)}. ` : ""}${s.needs_review ? `Требуют проверки и исключены из метрик: ${num(s.needs_review)}. ` : ""}Проверено судьёй: ${num(s.judge_checked)}. ${data.assets_are_draft ? "Рубрика и примеры находятся на настройке." : ""}`;
  $("improve-rows").replaceChildren();
  if (!data.to_improve.length) emptyRow($("improve-rows"), 4, s.included_conversations ? "Подтверждённых замечаний по выбранным критериям нет." : "Замечания появятся после анализа разговоров.");
  data.to_improve.forEach(item => {
    const row = el("tr"), heading = el("td"), episodes = el("td");
    heading.append(el("b", null, item.title));
    episodes.append(el("span", "sp-num", `${num(item.count)} из ${num(item.evaluated_count)}`), el("small", null, pct(item.rate)));
    item.conversation_ids.forEach(id => {const button = el("button", "sp-evidence-link", id); button.addEventListener("click", () => openCase(id)); episodes.append(button);});
    row.append(heading, episodes, el("td", "sp-delta", delta(item.delta_pp)), el("td", null, item.action)); $("improve-rows").append(row);
  });
  $("good-cards").replaceChildren();
  if (!data.what_is_good.length) $("good-cards").append(el("p", "sp-empty-inline", "Сильные стороны появятся после анализа применимых критериев."));
  data.what_is_good.forEach(item => {
    const card = el("article", "sp-strength-card");
    card.append(el("span", null, "ПОДТВЕРЖДЁННОЕ ДЕЙСТВИЕ"), el("h4", null, item.title), el("div", "sp-strength-count", num(item.count)),
      el("div", "sp-strength-share", `${pct(item.rate)} применимых оценённых случаев`), el("p", null, item.action));
    const button = el("button", null, "Открыть разговор"); button.addEventListener("click", () => openCase(item.conversation_ids[0])); card.append(button); $("good-cards").append(card);
  });
}
function emptyRow(body, columns, text) {const row = el("tr"), cell = el("td", "sp-empty-inline", text); cell.colSpan = columns; row.append(cell); body.append(row);}
function renderJournal(data) {
  $("journal-count").textContent = `${num(data.total)} разговоров · нажмите на номер, чтобы открыть разбор`;
  $("journal-rows").replaceChildren();
  if (!data.items.length) emptyRow($("journal-rows"), 8, "Разговоров за выбранный период нет.");
  data.items.forEach(item => {
    const row = el("tr"), first = el("td"), button = el("button", "sp-call-open", item.conversation_id);
    button.addEventListener("click", () => openCase(item.conversation_id)); first.append(button);
    const date = new Intl.DateTimeFormat("ru-RU", {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow"}).format(new Date(item.started_at));
    const duration = item.duration_seconds == null ? "—" : `${Math.floor(item.duration_seconds/60)}:${String(item.duration_seconds%60).padStart(2,"0")}`;
    row.append(first, el("td", null, item.employee_name), el("td", null, date), el("td", null, duration), el("td", null, outcomes[item.outcome] || "Нет разбора"),
      el("td", null, tones[item.sentiment_end] || "—"), el("td", null, num(item.issue_count)),
      el("td", null, item.judge_verdict === "pass" ? "Проверен судьёй" : item.judge_verdict ? "Нужна проверка" : "Не проверен судьёй"));
    $("journal-rows").append(row);
  });
  $("page-label").textContent = data.total ? `${num((data.page-1)*data.page_size+1)}–${num(Math.min(data.page*data.page_size,data.total))} из ${num(data.total)}` : "0 разговоров";
  $("previous-page").disabled = state.page <= 1;
  $("next-page").disabled = state.page*data.page_size >= data.total;
}
async function openCase(id) {
  const sequence = ++state.caseSequence, dialog = $("case-dialog");
  $("case-title").textContent = id; $("case-meta").textContent = "Загрузка…"; $("case-content").replaceChildren();
  if (!dialog.open) dialog.showModal();
  try {
    const data = await api(`/api/conversations/${encodeURIComponent(id)}`);
    if (sequence !== state.caseSequence || !dialog.open) return;
    const conversation = data.conversation, analysis = data.analysis?.result;
    $("case-meta").textContent = `${conversation.employee_name} · ${analysis ? outcomes[analysis.outcome.value] : "Разбор пока отсутствует"}${data.judgment ? ` · Судья: ${data.judgment.result.verdict}` : " · Не проверен судьёй"}`;
    const columns = el("div", "sp-case-columns"), transcript = el("section"), review = el("section");
    transcript.append(el("h4", null, "Полный доступный разговор"));
    const turns = new Map(conversation.utterances.map(t => [t.id, t]));
    conversation.utterances.forEach(t => {
      const block = el("div", `sp-turn ${t.role}`); block.id = `turn-${t.id}`;
      block.append(el("span", null, `${t.id} · ${t.role === "customer" ? "Клиент" : t.role === "seller" ? "Сотрудник" : "Пометка записи"}`), el("p", null, t.text)); transcript.append(block);
    });
    review.append(el("h4", null, "Разбор по критериям"));
    if (!analysis) review.append(el("p", null, "Этот разговор ещё не имеет актуального валидного разбора."));
    else Object.entries(analysis.criteria).forEach(([code, criterion]) => {
      const block = el("section", "sp-case-conclusion");
      block.append(el("b", null, `${titles[code]} · ${statuses[criterion.status]}`), el("p", null, criterion.reason));
      if (!criterion.evidence_turn_ids.length) block.append(el("small", null, "Область проверки — весь доступный эпизод. См. обоснование применимости."));
      criterion.evidence_turn_ids.forEach(turnId => {
        const turn = turns.get(turnId); if (!turn) return;
        const quote = el("blockquote", "sp-evidence-quote", `${turnId}: «${turn.text}»`); block.append(quote);
      });
      const note = [...analysis.to_improve, ...analysis.what_is_good].find(n => n.code === code);
      if (note) block.append(el("p", "sp-case-action", note.action));
      review.append(block);
    });
    columns.append(transcript, review); $("case-content").append(columns);
  } catch (_) {if (sequence === state.caseSequence) $("case-meta").textContent = "Не удалось открыть разговор. Попробуйте ещё раз.";}
}
const svgNS = "http://www.w3.org/2000/svg";
function svg(tag, attrs = {}, text) {const node = document.createElementNS(svgNS, tag); Object.entries(attrs).forEach(([k,v]) => node.setAttribute(k,String(v))); if (text != null) node.textContent = text; return node;}
function renderChart(container, rows, rates) {
  container.replaceChildren();
  if (!rows.length || !rows.some(r => r.included_conversations)) {container.append(el("p", "sp-empty-inline", "График появится после анализа разговоров.")); return;}
  const width = Math.max(250, Math.floor(container.clientWidth)), height = 225;
  const left=45, right=24, bottom=36, top=18, plotW=width-left-right, plotH=height-top-bottom;
  const series = rates ? [{label:"Доля заявок", color:"var(--sp-accent)", value:r=>r.outcome_rates.application_agreed}, {label:"Негативная тональность", color:"var(--sp-red)", value:r=>r.sentiment_rates.negative}]
    : [{label:"Заявки",color:"var(--sp-accent)",value:r=>r.outcomes.application_agreed},{label:"Отказы",color:"var(--sp-red)",value:r=>r.outcomes.declined}];
  const max = rates ? 1 : Math.max(1,...rows.flatMap(r=>series.map(s=>s.value(r)||0)));
  const step = rates ? .25 : Math.max(1,Math.ceil(max/4)), ceiling = step*4;
  const dates = rows.map(r=>Date.parse(`${r.month}-01T00:00:00Z`)), minDate=Math.min(...dates), maxDate=Math.max(...dates);
  const x=(i)=>maxDate===minDate ? left+plotW/2 : left+24+(dates[i]-minDate)/(maxDate-minDate)*(plotW-48);
  const y=(v)=>top+plotH-(v/ceiling)*plotH;
  const chart=svg("svg",{viewBox:`0 0 ${width} ${height}`,role:"img","aria-label":rates?"Доля заявок и негативной тональности по месяцам":"Количество заявок и отказов по месяцам"});
  for(let i=0;i<=4;i++){const value=i*step;chart.append(svg("line",{x1:left,y1:y(value),x2:width-right,y2:y(value),stroke:"var(--sp-line)"}),svg("text",{x:left-8,y:y(value)+4,"text-anchor":"end",fill:"var(--sp-muted)","font-size":12},rates?pct(value):num(value)));}
  rows.forEach((r,i)=>{if(rows.length<7 || i===rows.length-1 || i%Math.ceil(rows.length/5)===0) chart.append(svg("text",{x:x(i),y:height-10,"text-anchor":"middle",fill:"var(--sp-muted)","font-size":12},monthLabel(r.month,true)));});
  series.forEach((s,si)=>{
    let segment=[];
    const flush=()=>{if(segment.length>1)chart.append(svg("polyline",{points:segment.join(" "),fill:"none",stroke:s.color,"stroke-width":2,"stroke-dasharray":si?"5 4":"none"}));segment=[];};
    rows.forEach((r,i)=>{
      if(!r.included_conversations || s.value(r)==null){flush();return;}
      const value=s.value(r),px=x(i),py=y(value);
      const mark=svg("circle",{cx:px,cy:py,r:4,fill:s.color});
      mark.append(svg("title",{},`${monthLabel(r.month)} · ${s.label}: ${rates?pct(value):num(value)}`));chart.append(mark);segment.push(`${px},${py}`);
    });flush();
  });
  const legend=el("div","sp-chart-legend");series.forEach((s,i)=>{const item=el("span"),swatch=el("i");swatch.style.borderColor=s.color;swatch.style.borderTopStyle=i?"dashed":"solid";item.append(swatch,document.createTextNode(s.label));legend.append(item);});
  container.append(chart,legend);
}
function renderCharts(){if(!state.dashboard)return;renderChart($("volume-chart"),state.dashboard.monthly,false);renderChart($("rate-chart"),state.dashboard.monthly,true);}
$("employee").addEventListener("change",()=>{state.employee=$("employee").value;state.page=1;refresh();});
$("refresh").addEventListener("click",async()=>{$("refresh").disabled=true;try{await boot();}finally{$("refresh").disabled=false;}});
$("month").addEventListener("change",()=>{state.month=$("month").value;state.page=1;refresh();});
$("sort").addEventListener("change",()=>{state.sort=$("sort").value;state.page=1;refresh();});
document.querySelectorAll("[data-top]").forEach(button=>button.addEventListener("click",()=>{state.top=Number(button.dataset.top);document.querySelectorAll("[data-top]").forEach(b=>{b.classList.toggle("active",b===button);b.setAttribute("aria-pressed",String(b===button));});refresh();}));
$("previous-page").addEventListener("click",()=>{if(state.page>1){state.page--;refresh();}});
$("next-page").addEventListener("click",()=>{state.page++;refresh();});
$("close-case").addEventListener("click",()=>{$("case-dialog").close();state.caseSequence++;});
new ResizeObserver(renderCharts).observe($("volume-chart"));
new ResizeObserver(renderCharts).observe($("rate-chart"));
boot();
