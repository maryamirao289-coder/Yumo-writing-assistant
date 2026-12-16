import { profiles } from "./profiles";
import {
  $,
  btn as b,
  esc as h,
  field as f,
  select as sel,
  icon,
  landscape,
  modal,
  toast,
  md,
} from "./view";
import { review } from "./review";
const root = $("main"),
  dialog = $("dialog"),
  ls = new Proxy(
    {},
    {
      set(o, k, v) {
        o[k] = v;
        if (ready) api("preferencesSave", { prefs: { ...o } });
        return true;
      },
    },
  );
let ready = false;
let switching = false;
let home,
  book,
  doc,
  tab = "作品书架",
  panel = "AI 助手",
  mode = "常规写作",
  dirty = false,
  pending,
  revision = 0,
  saved = "",
  queue = Promise.resolve(),
  job = "",
  query = "",
  fold = false,
  preview = false;
const types = [
  "长篇小说",
  "短篇小说",
  "征文模式",
  "技术文档",
  "散文随笔",
  "剧本",
  "非虚构",
  "其他",
];
const modes = ["常规写作", "征文模式", "技术文档"],
  states = ["构思中", "草稿", "待修改", "已定稿"],
  codes = ["idea", "draft", "revision", "final"];
const cats = ["outline", "character", "setting", "inspiration", "reference"],
  names = ["大纲", "人物", "设定", "灵感", "资料"];
const text = () => $("#paper")?.value || "",
  id = () => doc?.id;
const count = (t) =>
  (
    t
      .replace(/!\[[^\]]*\]\(data:image\/[^)]+\)/g, "")
      .match(/[\u3400-\u9fff]|[a-zA-Z0-9]+/g) || []
  ).length;
const api = async (action, data = {}) => {
  const res = await window.pywebview.api.request(action, {
    wid: book?.work.id,
    id: id(),
    ...data,
  });
  if (res.error) throw Error(res.error);
  return res.value;
};
window.onunhandledrejection = (e) => toast(e.reason.message);
window.onerror = (m) => toast(m);
function theme() {
  document.body.classList.toggle("night", ls.theme === "dark");
}
const logo = `<strong>${icon("Feather")}羽墨</strong>`;
async function shelf() {
  await flush();
  home = await api("home");
  book = doc = null;
  preview = false;
  query = "";
  root.className = "library";
  root.innerHTML = `<nav>${logo}${["作品书架", "我的收藏", "灵感箱", "归档作品"].map((t, i) => b("tab", t, ["Library", "Star", "Lightbulb", "Archive"][i], t, t === tab ? "chosen" : "")).join("")}
 <div class="spacer"></div><article><small>今日写作</small><h2>${home.today.toLocaleString()} 字</h2><small>累计 ${home.works.reduce((a, x) => a + x.word_count, 0).toLocaleString()} 字</small></article>
 ${b("backup", window.Mobile ? "导出书房" : "备份书房", "Download") + b("profiles", "AI 设置", "Settings")}${b("theme", ls.theme === "dark" ? "浅色外观" : "深色外观", ls.theme === "dark" ? "Sun" : "Moon")}<small>羽墨 2.0.1</small></nav>
 <div class="room"><header><h1>${tab}</h1><div class="spacer"></div>${b("import", "导入", "Upload")}${tab === "灵感箱" ? b("idea", "记录灵感", "Plus", "", "primary") : b("create", "新建作品", "Plus", "", "primary")}</header>
 <header class="filters">${icon("Search")}<input id="query" placeholder="搜索标题、简介或类型"><small id="total"></small><div class="spacer"></div>${tab === "灵感箱" ? "" : sel("order", ["最近写作", "字数最多", "最新创建"], ls.order) + b("view", "", "LayoutGrid", "card", "", "卡片视图") + b("view", "", "BookMarked", "wood", "", "实体书架")}</header><div id="grid"></div></div>`;
  $("#query").oninput = (e) => {
    query = e.target.value.trim().toLowerCase();
    cards();
  };
  if ($("[name=order]"))
    $("[name=order]").onchange = (e) => {
      ls.order = e.target.value;
      cards();
    };
  cards();
}
const flag = (key, w) => home.prefs["works." + key].includes(w.id);
function cards() {
  const grid = $("#grid"),
    wood = ls.view === "wood" && tab !== "灵感箱";
  grid.className = wood ? "wood" : "cards";
  document
    .querySelectorAll("[data-a=view]")
    .forEach((el) =>
      el.classList.toggle("chosen", el.dataset.id === (wood ? "wood" : "card")),
    );
  let rows = home.works.filter(
    (w) =>
      (w.status === "archived") === (tab === "归档作品") &&
      (tab !== "我的收藏" || flag("favorites", w)) &&
      [w.title, w.description, w.category]
        .join(" ")
        .toLowerCase()
        .includes(query),
  );
  if (ls.order === "字数最多") rows.sort((a, b) => b.word_count - a.word_count);
  if (ls.order === "最新创建")
    rows.sort((a, b) => b.created_at.localeCompare(a.created_at));
  rows.sort((a, b) => flag("pinned", b) - flag("pinned", a));
  if (tab === "灵感箱")
    rows = home.ideas.filter((x) =>
      (x.title + x.tags + x.content).toLowerCase().includes(query),
    );
  $("#total").textContent = rows.length + " 项";
  $("#resume")?.remove();
  if (
    tab === "作品书架" &&
    !query &&
    home.works.some((w) => w.status === "active")
  ) {
    const w = home.works.find((w) => w.status === "active");
    grid.insertAdjacentHTML(
      "beforebegin",
      `<section id="resume"><div><small>继续写作</small><h3>${h(w.title)}</h3></div><div class="spacer"></div><small>${w.word_count.toLocaleString()} 字</small>${b("open", "接着写", "Feather", w.id, "primary")}</section>`,
    );
  }
  grid.innerHTML =
    rows
      .map((w, i) => {
        if (tab === "灵感箱")
          return `<article data-a="idea" data-id="${w.id}"><small>${h(w.tags || "灵感")}</small><h2>${h(w.title)}</h2><p>${h(w.content.slice(0, 140))}</p></article>`;
        let color = /^#[0-9a-f]{6}$/i.test(w.cover_color)
          ? w.cover_color
          : "#326361";
        return `<article class="card" data-a="${w.status === "archived" ? "manage" : "open"}" data-id="${w.id}"><div class="cover" style="background-color:${color}" data-a="${w.status === "archived" ? "manage" : "open"}" data-id="${w.id}">${landscape(i)}<small>${flag("pinned", w) ? "置顶  ·  " : ""}${h(w.category)}</small><h2>${h(w.title)}</h2></div>
 <section><h3>${h(w.title)}</h3><p>${h(w.description || "一部正在生长的作品")}</p></section>
 <footer><small>${w.word_count.toLocaleString()} 字 · ${w.chapter_count} 章</small><div class="spacer"></div>${b("star", "", "Star", w.id, flag("favorites", w) ? "gold" : "", "收藏") + b("manage", "", "Ellipsis", w.id, "", "作品管理")}</footer></article>`;
      })
      .join("") ||
    `<div class="empty">${icon("BookOpen")}<h2>${query ? "没有匹配的结果" : tab === "作品书架" ? "从第一页开始" : "这里暂时为空"}</h2>${tab === "作品书架" ? b("create", "新建作品", "Plus", "", "primary") : ""}</div>`;
}
function editBook(w) {
  modal(
    w ? "作品管理" : "新建作品",
    f("title", "作品名称", w?.title) +
      `<label>类型${sel("category", types, w?.category)}</label>` +
      f("description", "简介", w?.description, "area") +
      (w
        ? f("cover_color", "封面颜色", w.cover_color, "color") +
          b("pin", flag("pinned", w) ? "取消置顶" : "置顶", "Pin", w.id) +
          (w.status === "archived"
            ? b("deleteWork", "彻底删除", "Trash2", w.id)
            : "") +
          b("archive", w.status === "active" ? "归档" : "恢复", "Archive", w.id)
        : ""),
    "保存",
    async (fields) => {
      if (!fields.title.trim()) throw Error("请填写作品名称");
      if (w) {
        await api("editWork", { wid: w.id, fields });
        await shelf();
      } else {
        let wid = await api("create", fields);
        await open(wid);
      }
    },
  );
}
async function reload() {
  book = await api("open");
}
async function open(wid, key) {
  await flush();
  book = await api("open", { wid });
  doc = null;
  preview = false;
  mode =
    ls["mode" + wid] ||
    (modes.includes(book.work.category) ? book.work.category : modes[0]);
  root.className = "desk";
  result = null;
  aiDraft = { task: "综合点评", instruction: "" };
  root.innerHTML = `<header>${b("home", "书架", "ChevronLeft")}<h3>${h(book.work.title)}</h3>${sel("mode", modes, mode)}<span id="special"></span><div class="spacer"></div><small id="saved">已保存</small>${b("find", "", "Search", "", "", "全书搜索与替换") + b("focus", "", "Maximize", "", "", "专注模式") + b("export", "", "Download", "", "", "导出") + b("profiles", "", "Settings", "", "", "AI 设置")}</header>
 <div class="body"><aside id="left"></aside><div class="center"><header>${b("left", "", "PanelLeft", "", "", "目录")}<div id="formats"></div><div class="spacer"></div>${b("preview", "", "Eye", "", "", "Markdown 预览") + b("right", "", "PanelRight", "", "", "助手")}</header>
 <div class="sheet"><input id="title" placeholder="章节标题"><div class="pages"><textarea id="paper" spellcheck="false" placeholder="在这里落下第一笔…"></textarea><div class="markdown" hidden></div></div></div>
 <footer><small id="counter"></small><div class="spacer"></div>${b("size", "A−", "", "-1") + b("size", "A+", "", "1") + b("timer", "25 分钟", "Timer")}${sel("status", states)}</footer></div><aside id="right"></aside></div>`;
  $("#paper").style.fontSize = (ls.font || 18) + "px";
  $("[name=mode]").onchange = (e) => {
    mode = ls["mode" + wid] = e.target.value;
    formats();
  };
  for (let el of [$("#paper"), $("#title"), $("[name=status]")])
    el.oninput = changed;
  $("#paper").onselect = metrics;
  formats();
  await load(key || book.last);
}
function formats() {
  $("#special").innerHTML =
    mode === modes[1]
      ? b("contest", "征文要求", "ClipboardList")
      : mode === modes[2]
        ? b("templates", "模板", "FileText")
        : "";
  $("#formats").innerHTML =
    ["标题", "粗体", "斜体", "引用", "列表", "代码", "表格", "链接"]
      .map((t, i) => b("format", t, "", i))
      .join("") +
    b("image", "图片") +
    b("line", "分隔线") +
    b("undo", "撤销") +
    b("redo", "重做");
  root.classList.toggle("technical", mode === modes[2]);
}
function tree() {
  const docs = book.docs.filter((d) => !d.deleted_at);
  const chapters = (parent) =>
    docs
      .filter((d) => d.type === "chapter" && d.parent_id === parent)
      .map((d) =>
        b(
          "chapter",
          d.title,
          d.status === "final" ? "Check" : "FileText",
          d.id,
          d.id === id() ? "chosen" : "",
        ),
      )
      .join("");
  $("#left").innerHTML =
    `<header>${b("left", "", "ChevronLeft", "", "", "收起目录")}<h3>卷章目录</h3><div class="spacer"></div>${b("newdoc", "", "Plus", "", "", "新增章节或卷")}</header>${docs
      .filter((d) => d.type === "volume")
      .map(
        (d) =>
          `<details open><summary data-volume="${h(d.id)}">${h(d.title)}</summary>${chapters(d.id)}</details>`,
      )
      .join(
        "",
      )}${chapters(null)}<hr>${b("organize", "整理卷章", "Library") + b("notes", "作品资料", "NotebookPen") + b("trashbin", "回收站", "Trash2")}`;
  document
    .querySelectorAll("#left [data-a=chapter],#left summary")
    .forEach((el) => {
      el.draggable = true;
      el.ondragstart = (e) =>
        e.dataTransfer.setData(
          "application/yumo",
          el.dataset.id || el.dataset.volume,
        );
      el.ondragover = (e) => e.preventDefault();
      el.ondrop = async (e) => {
        e.preventDefault();
        const from = docs.find(
            (x) => x.id === e.dataTransfer.getData("application/yumo"),
          ),
          to = docs.find((x) => x.id === (el.dataset.id || el.dataset.volume));
        if (
          !from ||
          from === to ||
          (from.type === "volume" && to.type !== "volume")
        )
          return;
        let parent =
          from.type === "chapter" && to.type === "volume"
            ? to.id
            : to.parent_id;
        let list = docs.filter(
          (x) => x.type === from.type && x !== from && x.parent_id === parent,
        );
        let i = list.indexOf(to);
        list.splice(
          i < 0
            ? list.length
            : i +
                Number(
                  e.clientY >
                    el.getBoundingClientRect().top + el.offsetHeight / 2,
                ),
          0,
          from,
        );
        await flush();
        await api("move", {
          updates: list.map(({ id }, sort_order) => ({
            id,
            parent_id: parent,
            sort_order,
          })),
        });
        await reload();
        tree();
      };
    });
}
async function load(key) {
  if (switching) return;
  switching = true;
  const editor = $("#paper");
  editor.readOnly = $("#title").readOnly = true;
  try {
    await flush();
    let list = book.docs.filter((x) => !x.deleted_at && x.type === "chapter");
    let next = list.find((x) => x.id === key) || list[0];
    if (next) Object.assign(next, await api("doc", { id: next.id }));
    doc = next;
    const paper = $("#paper");
    paper.disabled = $("#title").disabled = $("[name=status]").disabled = !doc;

    paper.value = saved = doc?.text || "";
    $("#title").value = doc?.title || "";
    $("[name=status]").value = states[codes.indexOf(doc?.status)] || states[1];
    paper.setSelectionRange(+doc?.cursor || 0, +doc?.cursor || 0);
    paper.scrollTop = Math.max(
      0,
      (paper.value.slice(0, paper.selectionStart).split("\n").length - 3) *
        parseFloat(getComputedStyle(paper).lineHeight),
    );
    tree();
    metrics();
    if (doc?.recovery) {
      panel = "版本";
      root.classList.toggle("showRight", innerWidth <= 1060);
      toast("发现异常退出草稿，请在版本中预览并恢复");
      await api("seenRecovery");
    }
    await side();
  } finally {
    switching = false;
    editor.readOnly = false;
    if ($("#title")) $("#title").readOnly = false;
  }
}
let paint, draftTimer, maxTimer;
function metrics() {
  if (!book) return;
  const p = $("#paper");
  $("#counter").textContent =
    count(p.value) +
    " 字" +
    (p.selectionEnd > p.selectionStart
      ? " · 选中 " +
        count(p.value.slice(p.selectionStart, p.selectionEnd)) +
        " 字"
      : "");
  if (preview) $(".markdown").innerHTML = md(p.value);
}
function changed() {
  if (!doc || switching) return;
  revision++;
  dirty = true;
  $("#saved").textContent = "保存中…";
  clearTimeout(pending);
  clearTimeout(paint);
  paint = setTimeout(metrics, 130);
  pending = setTimeout(flush, 280);
  if (!maxTimer) maxTimer = setTimeout(flush, 1500);
  if (!window.Mobile && !draftTimer)
    draftTimer = setTimeout(() => {
      draftTimer = 0;
      if (!dirty || !doc) return;
      let args = { id: id(), text: text() };
      queue = queue
        .catch(() => {})
        .then(() => api("draft", args))
        .catch(() => toast("应急草稿写入失败，请及时保存"));
    }, 160);
}
function flush() {
  clearTimeout(maxTimer);
  clearTimeout(draftTimer);
  maxTimer = draftTimer = 0;
  clearTimeout(pending);
  if (
    !dirty &&
    doc &&
    $("#paper") &&
    +doc.cursor !== $("#paper").selectionStart
  ) {
    doc.cursor = $("#paper").selectionStart;
    const args = { id: id(), cursor: doc.cursor };
    queue = queue.catch(() => {}).then(() => api("cursor", args));
  }
  if (!dirty || !doc) return queue;
  const r = revision,
    current = doc,
    body = text(),
    wid = book.work.id;
  const args = {
    id: id(),
    wid,
    title: $("#title").value || "未命名",
    summary: doc.summary,
    status: codes[$("[name=status]").selectedIndex],
    cursor: $("#paper").selectionStart,
    text: body,
    changed: body !== saved || dirty,
  };
  queue = queue
    .catch(() => {})
    .then(async () => {
      await api("save", args);
      Object.assign(current, args);
      if (r === revision && current === doc) {
        dirty = false;
        saved = body;
        $("#saved").textContent = "已保存";
        if ($("#left [data-a=chapter].chosen")?.textContent !== args.title)
          tree();
      }
    })
    .catch((err) => {
      $("#saved").textContent = "保存失败";
      throw err;
    });
  return queue;
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) flush();
});
window.addEventListener("blur", () => flush());
window.flushAndClose = () => {
  flush()
    .then(() => {
      if (!dirty) window.pywebview.api.exit_app();
      else window.flushAndClose();
    })
    .catch(() => toast("未能保存，已暂停退出，请检查存储空间并重试"));
  return true;
};
function replace(start, end, value) {
  const p = $("#paper");
  p.focus();
  p.setSelectionRange(start, end);
  if (!document.execCommand("insertText", false, value))
    p.setRangeText(value, start, end, "end");
  changed();
}
function format(i) {
  if (!doc || switching) return;
  const p = $("#paper"),
    [a, z, s] = [
      ["## ", "", "标题"],
      ["**", "**", "重点"],
      ["*", "*", "文字"],
      ["> ", "", "引用"],
      ["- ", "", "列表项"],
      ["\n```text\n", "\n```\n", "代码"],
      ["\n", "", "| 列名 | 说明 |\n| --- | --- |\n| 值 | 内容 |\n"],
      ["[", "](https://)", "链接文字"],
    ][i];
  replace(
    p.selectionStart,
    p.selectionEnd,
    a + (text().slice(p.selectionStart, p.selectionEnd) || s) + z,
  );
}

const panels = ["AI 助手", "批注", "版本", "统计"];
let aiDraft = { task: "综合点评", instruction: "" },
  result = null;
async function side() {
  const el = $("#right");
  el.innerHTML = `<header>${panels.map((t, i) => b("panel", "", ["Sparkles", "NotebookPen", "History", "ChartColumn"][i], t, panel === t ? "chosen" : "", t)).join("")}${b("right", "", "X", "", "", "收起助手")}</header><h2>${panel}</h2><section></section>`;
  let area = el.querySelector("section");
  if (!doc) {
    area.innerHTML = b("newdoc", "新增章节", "Plus");
    return;
  }
  if (panel === "AI 助手") {
    area.innerHTML = `<label>处理范围${sel("range", ["当前章节", "选中文字"])}</label><label>任务${sel("task", ["综合点评", "逻辑检查", "润色文字", "扩写细节", "精简压缩", "调整语气", "指定任务"], aiDraft.task)}</label>${f("instruction", "补充要求", aiDraft.instruction, "area")}
 <details><summary>附带资料 · 默认不发送</summary>${[...book.notes, ...book.docs.filter((d) => d.summary && !d.deleted_at)].map((n) => `<label class="inline"><input type="checkbox" value="${h(n.id)}">${h(n.title)}</label>`).join("") || "<small>暂无资料</small>"}</details>
 ${b(job ? "cancel" : "ai", job ? "取消生成" : "开始处理", "Sparkles", "", "primary wide")}${result ? b("result", "查看上次结果", "Eye") : ""}<p>仅将所选文本、勾选资料及作品规则发给已启用的 API。</p>${b("rules", "作品规则与目标", "Settings")}`;
    $("[name=task]").onchange = (e) => (aiDraft.task = e.target.value);
    $("[name=instruction]").oninput = (e) =>
      (aiDraft.instruction = e.target.value);
  } else if (panel === "批注") {
    area.innerHTML =
      b("mark", "添加批注", "Plus", "comment") +
      b("mark", "待办", "Plus", "todo") +
      doc.marks
        .map(
          (m) =>
            `<article>${b("goto", m.content, "", m.id)}<p>${h(m.excerpt)}</p>${b("done", m.done ? "恢复" : "完成", "Check", m.id) + b("dropMark", "", "Trash2", m.id)}</article>`,
        )
        .join("");
  } else if (panel === "版本") {
    await flush();
    let versions = await api("history", { light: true });
    area.innerHTML =
      b("snapshot", "新建快照", "Plus") +
      versions
        .map((v) =>
          b(
            "version",
            v.created_at.replace("T", " ") + " · " + v.reason,
            "",
            v.id,
          ),
        )
        .join("");
  } else {
    await flush();
    let { stats, goal, trend } = await api("open");
    area.innerHTML = `<small>今日进度</small><h2>${stats.today} / ${h(goal)} 字</h2><progress value="${stats.today}" max="${h(goal)}"></progress><p>共 ${stats.total} 字 · 定稿 ${stats.final} / ${stats.chapters} 章</p><h3>近七天</h3>${trend.map((t) => `<p>${t.date.slice(5)}　${t.words} 字</p><progress value="${t.words}" max="${Math.max(1, ...trend.map((x) => x.words))}"></progress>`).join("")}${b("rules", "调整目标", "Settings")}`;
  }
}
function contest() {
  let n = book.notes.find((x) => x.title === "征文要求（模式配置）");
  let defaults = {
    主题: "",
    最少字数: 800,
    最多字数: 1200,
    征文要求: "",
    文体与读者: "散文",
    必含关键词: "",
    禁用词: "",
    其他限制: "",
    参考资料: "",
  };
  try {
    Object.assign(defaults, JSON.parse(n.content));
  } catch {}
  modal(
    "征文工作台",
    Object.entries(defaults)
      .map(([k, v]) =>
        f(
          k,
          h(k),
          v,
          ["征文要求", "其他限制", "参考资料"].includes(k) ? "area" : "text",
        ),
      )
      .join("") +
      b("material", "导入资料", "Upload") +
      b("check", "检查当前稿", "Check") +
      b("saveBrief", "仅保存要求", "NotebookPen") +
      "<p>将以上内容发送给已启用的 AI。字数或用词不符时自动修订一次，最多两次请求。生成结果另存新章。</p>",
    "生成征文",
    async (brief) => {
      if (job) throw Error("已有任务正在执行");
      await saveBrief(brief);
      run(brief);
    },
  );
}
async function saveBrief(brief) {
  await api("check", { brief, text: "" });
  let title = "征文要求（模式配置）";
  await api("note", {
    id: book.notes.find((x) => x.title === title)?.id,
    type: "reference",
    title,
    tags: "征文要求",
    content: JSON.stringify(brief, null, 2),
  });
  await reload();
}
async function run(brief) {
  if (job) throw Error("已有任务正在执行");
  await flush();
  const p = $("#paper"),
    selected = !brief && $("[name=range]").value === "选中文字";
  const start = selected ? p.selectionStart : 0,
    end = selected ? p.selectionEnd : text().length,
    source = text().slice(start, end);
  if (!brief && !source.trim()) throw Error("请先输入或选中文字");
  let task = aiDraft.task,
    instruction = aiDraft.instruction;
  if (!brief && ["指定任务", "调整语气"].includes(task) && !instruction.trim())
    throw Error("请输入补充要求");
  let context = [...document.querySelectorAll("#right input:checked")]
    .map((x) => [...book.notes, ...book.docs].find((n) => n.id === x.value))
    .map((n) => n.title + "\n" + (n.summary || n.content))
    .join("\n")
    .slice(0, 14000);
  const wid = book.work.id,
    key = id(),
    original = text(),
    token = (job = crypto.getRandomValues(new Uint32Array(4)).join("-"));
  let payload = {
    job,
    task,
    text: source,
    instruction,
    context,
    work: book.work.title,
    chapter: doc?.title || "",
    brief,
    rules:
      book.rules +
      (mode === modes[2]
        ? "\n保留 Markdown 结构、代码和参数名，不确定处标注待确认。"
        : ""),
  };
  panel = panels[0];
  root.classList.toggle("showRight", innerWidth <= 1060);
  await side();
  try {
    let answer = await api("ai", payload);
    if (!answer || job !== token) return;
    if (brief) {
      let [article, num, issues] = answer;
      let newId = await api("add", {
        wid,
        title: brief["主题"] + " · 征文初稿",
        type: "chapter",
        text: article,
      });
      if (book?.work.id === wid) {
        await flush();
        await reload();
        await load(newId);
      }
      if (dialog.open || book?.work.id !== wid) {
        toast("已另存征文初稿，请打开原作品查看");
        return;
      }
      modal(
        "已另存征文初稿",
        `<h3>${num} 字</h3><p>${h(issues.join("，") || "字数及指定用词检查通过")}。请审阅事实、主题和其他限制。</p>`,
      );
    } else {
      result = { wid, key, original, source, start, end, answer, task };
      if (id() === key && !dialog.open)
        review(result, { id, text, api, reload, flush, replace });
      else toast("处理完成，可在 AI 助手查看结果");
    }
  } finally {
    if (job === token) {
      job = "";
      if (book && panel === panels[0]) await side();
    }
  }
}
async function add(title, body = "", type = "chapter", parent = null) {
  await flush();
  const key = await api("add", { type, title, text: body, parent });
  await reload();
  await load(type === "chapter" ? key : id());
  if (innerWidth <= 870) root.classList.remove("showLeft");
}
const volumes = () =>
  `<label>所属卷<select name="parent"><option value="">未分卷</option>${book.docs
    .filter((x) => x.type === "volume")
    .map(
      (x) =>
        `<option value="${h(x.id)}" ${doc?.parent_id === x.id ? "selected" : ""}>${h(x.title)}</option>`,
    )
    .join("")}</select></label>`;
function note(n, idea = false, seed = "") {
  modal(
    idea ? "灵感箱" : "作品资料",
    (!idea ? sel("kind", names, names[cats.indexOf(n?.type)]) : "") +
      f("title", "标题", n?.title) +
      f("tags", "标签", n?.tags) +
      f("content", "内容", n?.content || seed, "area") +
      (n ? b(idea ? "dropIdea" : "dropNote", "删除", "Trash2", n.id) : "") +
      (idea && n ? b("sendIdea", "复制到作品", "BookOpen", n.id) : ""),
    "保存",
    async ({ kind, ...fields }) => {
      fields.title = fields.title || "未命名";
      if (idea) {
        await api("idea", { id: n?.id, fields });
        await shelf();
      } else {
        await api("note", {
          ...fields,
          id: n?.id || null,
          type: cats[names.indexOf(kind)],
          link: n?.linked_document_id,
        });
        await reload();
        await side();
      }
    },
  );
}
const formData = () => Object.fromEntries(new FormData($("dialog form")));
let deadline = 0;
setInterval(() => {
  if (!deadline) return;
  let t = Math.ceil((deadline - Date.now()) / 1000);
  if (t <= 0) {
    deadline = 0;
    toast("专注时间结束，休息一下吧");
  }
  let el = $("[data-a=timer]");
  if (el)
    el.textContent =
      t > 0
        ? Math.floor(t / 60) + ":" + String(t % 60).padStart(2, "0")
        : "25 分钟";
}, 1000);
async function act(a, k, el) {
  if (!a || switching) return;
  let w = home.works.find((x) => x.id === k),
    m = doc?.marks.find((x) => x.id === k),
    p = $("#paper");
  switch (a) {
    case "close":
      dialog.close();
      break;
    case "home":
      if (job) {
        const token = job;
        job = "";
        await api("cancel", { id: token });
        toast("已停止接收本次 AI 结果");
      }
      root.inert = true;
      try {
        await shelf();
      } finally {
        root.inert = false;
      }
      break;
    case "tab":
      tab = k;
      await shelf();
      break;
    case "theme":
      ls.theme = ls.theme === "dark" ? "light" : "dark";
      theme();
      await shelf();
      break;
    case "backup":
      if (await api("backup"))
        toast(
          window.Mobile
            ? "已导出作品和灵感，不含历史和密钥"
            : "已保存完整作品库副本",
        );
      break;
    case "view":
      ls.view = k;
      cards();
      break;
    case "open":
      root.inert = true;
      try {
        if (ls.view === "wood") {
          el.classList.add("turn");
          await new Promise((r) => setTimeout(r, 360));
        }
        await open(k);
      } finally {
        root.inert = false;
      }
      break;
    case "create":
      editBook();
      break;
    case "manage":
      editBook(w);
      break;
    case "deleteWork":
      modal(
        "彻底删除作品",
        f("confirm", "请输入完整作品名确认删除 · " + h(w.title)) +
          "正文、资料与历史版本将无法恢复。",
        "永久删除",
        async ({ confirm }) => {
          await api("deleteWork", { wid: k, confirm });
          await shelf();
        },
      );
      break;
    case "archive":
      await api("editWork", {
        wid: k,
        fields: { status: w.status === "active" ? "archived" : "active" },
      });
      dialog.close();
      await shelf();
      break;
    case "pin":
    case "star":
      await api("flag", { wid: k, type: a === "pin" ? "pinned" : "favorites" });
      dialog.close();
      home = await api("home");
      cards();
      break;
    case "idea":
      note(
        home.ideas.find((x) => x.id === k),
        true,
      );
      break;
    case "sendIdea":
      modal(
        "复制到作品",
        home.works
          .map((x) => b("transfer", x.title, "BookOpen", x.id))
          .join("") || "请先创建作品",
      );
      dialog.dataset.idea = k;
      break;
    case "transfer":
      await api("note", {
        ...home.ideas.find((x) => x.id === dialog.dataset.idea),
        id: null,
        wid: k,
        type: "inspiration",
      });
      dialog.close();
      toast("已复制到作品资料");
      break;
    case "profiles":
    case "profile":
      await profiles(api, k);
      break;
    case "removeProfile":
      modal("删除这套配置？", "该配置的密钥也会被移除。", "删除", async () => {
        await api("profile", { id: k, remove: true });
        await profiles(api);
      });
      break;
    case "test": {
      const trial = { ...formData(), profileId: k };
      for (const key of ["secret", "base_url", "model"])
        trial[key] = trial[key].trim();
      if (!trial.model || !/^https?:\/\/\S+$/.test(trial.base_url))
        throw Error("请检查模型和 API 地址");
      el.textContent = "测试中…";
      try {
        await api("ai", {
          job: crypto.getRandomValues(new Uint32Array(4)).join("-"),
          task: "指定任务",
          text: "连接测试",
          trial,
          instruction: "只回答 OK",
          context: "",
          work: "",
          chapter: "",
        });
        toast("连接成功");
      } finally {
        el.textContent = "测试当前填写的配置";
      }
      break;
    }
    case "import":
    case "material": {
      let file = await api("import", { material: a === "material" });
      if (!file) return;
      if (a === "material") {
        $("[name=参考资料]").value += "\n" + file.text;
        return;
      }
      if (file.library && !file.wid) {
        await shelf();
        return;
      }
      if (file.wid) {
        home = await api("home");
        await open(file.wid);
        return;
      }
      if (!book) {
        let wid = await api("create", {
          title: file.title,
          description: "",
          category: "技术文档",
        });
        await open(wid);
        replace(0, 0, file.text);
        await flush();
      } else {
        await add(file.title, file.text);
        dialog.close();
      }
      break;
    }
    case "export":
      await flush();
      modal(
        "导出",
        ["md", "txt", "docx", "pdf", "json"]
          .map((fmt, i) =>
            window.Mobile && ["docx", "pdf"].includes(fmt)
              ? ""
              : b(
                  "write",
                  [
                    "当前章节 · Markdown",
                    "全书 · 纯文本",
                    "全书 · Word",
                    "全书 · PDF",
                    "作品备份 · 正文及资料 JSON",
                  ][i],
                  "Download",
                  fmt,
                  "wide",
                ),
          )
          .join(""),
      );
      break;
    case "write":
      if (await api("export", { format: k, text: text() })) {
        dialog.close();
        toast("已导出");
      }
      break;
    case "left":
    case "right":
      root.classList.remove("focus");
      root.classList.toggle(a === "left" ? "showLeft" : "showRight");
      root.classList.remove(a === "left" ? "showRight" : "showLeft");
      break;
    case "focus":
      root.classList.remove("showLeft", "showRight");
      root.classList.toggle("focus");
      p.focus();
      break;
    case "timer":
      deadline = deadline ? 0 : Date.now() + 1500000;
      el.textContent = deadline ? "25:00" : "25 分钟";
      break;
    case "size":
      ls.font = Math.min(32, Math.max(12, +(ls.font || 18) + Number(k)));
      p.style.fontSize = ls.font + "px";
      break;
    case "chapter":
      await load(k);
      if (innerWidth <= 870) root.classList.remove("showLeft");
      dialog.close();
      break;
    case "newdoc":
      modal(
        "新增卷章",
        sel("kind", ["章节", "卷"]) + f("title", "名称") + volumes(),
        "新建",
        (d) =>
          add(
            d.title || "未命名",
            "",
            d.kind === "卷" ? "volume" : "chapter",
            d.kind === "卷" ? null : d.parent || null,
          ),
      );
      break;
    case "organize":
      modal(
        "整理卷章",
        book.docs
          .filter((x) => !x.deleted_at)
          .map(
            (x) =>
              `<footer><h3>${h(x.title)}</h3><div class="spacer"></div>${b("rename", "改名", "", x.id) + b("up", "↑", "", x.id) + b("down", "↓", "", x.id) + (x.type === "chapter" ? b("trash", "", "Trash2", x.id) : "")}</footer>`,
          )
          .join("") +
          (doc
            ? volumes() + f("summary", "当前章摘要", doc.summary, "area")
            : "") +
          b("rules", "写作规则与目标"),
        doc ? "保存当前章分卷和摘要" : "",
        async (d) => {
          doc.summary = d.summary;
          changed();
          await flush();
          await api("move", {
            updates: [
              {
                id: id(),
                parent_id: d.parent || null,
                sort_order: doc.sort_order,
              },
            ],
          });
          await reload();
          await load(id());
        },
      );
      break;
    case "rename":
      modal(
        "改名",
        f("title", "标题", book.docs.find((x) => x.id === k).title),
        "保存",
        async (d) => {
          await flush();
          await api("rename", { id: k, title: d.title });
          await reload();
          await load(id());
        },
      );
      break;
    case "up":
    case "down": {
      let x = book.docs.find((x) => x.id === k),
        list = book.docs.filter(
          (d) =>
            !d.deleted_at && d.parent_id === x.parent_id && d.type === x.type,
        ),
        i = list.indexOf(x),
        j = i + (a === "up" ? -1 : 1);
      if (!list[j]) return;
      list.splice(j, 0, ...list.splice(i, 1));
      await api("move", {
        updates: list.map(({ id, parent_id }, sort_order) => ({
          id,
          parent_id,
          sort_order,
        })),
      });
      await reload();
      tree();
      await act("organize");
      break;
    }
    case "trashbin":
      modal(
        "回收站",
        book.docs
          .filter((x) => x.deleted_at)
          .map((x) => b("recover", "恢复 " + x.title, "History", x.id))
          .join("") || "回收站为空",
      );
      break;
    case "trash":
    case "recover":
      await flush();
      await api("trash", { id: k, restore: a === "recover" });
      await reload();
      await load(a === "recover" ? k : id());
      dialog.close();
      break;
    case "notes":
      modal(
        "作品资料",
        b("note", "新增资料", "Plus") +
          book.notes
            .map((n) =>
              b(
                "note",
                names[cats.indexOf(n.type)] + " · " + n.title + "  " + n.tags,
                "NotebookPen",
                n.id,
                "wide",
              ),
            )
            .join(""),
      );
      break;
    case "note":
      note(book.notes.find((n) => n.id === k));
      break;
    case "dropIdea":
    case "dropNote":
      modal("确认删除？", "删除后无法恢复。", "确认删除", async () => {
        await api(a, { id: k });
        if (book) {
          await reload();
          await side();
        } else await shelf();
      });
      break;
    case "panel":
      panel = k;
      await side();
      break;
    case "voice":
      $("[name=rules]").value +=
        "\n人物姓名：\n说话节奏：\n惯用词与禁用词：\n对话示例：";
      break;
    case "rules":
      modal(
        "写作偏好",
        f("goal", "每日目标", book.goal, "number") +
          b("voice", "插入人物语气模板") +
          f("rules", "作品规则 · 附加到本作品的 AI 请求", book.rules, "area"),
        "保存",
        async (d) => {
          await api("prefs", d);
          await reload();
          await side();
        },
      );
      break;
    case "mark": {
      let start = p.selectionStart,
        end = p.selectionEnd,
        excerpt = text().slice(start, end);
      if (start === end) {
        start = text().slice(0, start).lastIndexOf("\n") + 1;
        end = text().indexOf("\n", end);
        if (end < 0) end = text().length;
        excerpt = text().slice(start, end);
      }
      modal(
        k === "todo" ? "待办" : "批注",
        f("content", "内容", "", "area"),
        "保存",
        async (d) => {
          await api("mark", { ...d, type: k, start, end, excerpt });
          doc.marks = await api("marks");
          await side();
        },
      );
      break;
    }
    case "goto": {
      let pos = Number(m.start_index) || 0;
      if (m.excerpt && !text().startsWith(m.excerpt, pos))
        pos = text().indexOf(m.excerpt);
      if (pos < 0) throw Error("原文已变动");
      p.focus();
      p.setSelectionRange(pos, pos + m.excerpt.length);
      break;
    }
    case "done":
    case "dropMark":
      await api(a, { id: k, done: !m.done });
      doc.marks = await api("marks");
      await side();
      break;
    case "snapshot":
      await flush();
      await api("snapshot", { reason: "手动快照" });
      await side();
      break;
    case "version": {
      let v = { content: await api("versionText", { id: k }) };
      modal(
        "版本预览",
        "<pre>" + h(v.content) + "</pre>",
        "恢复并保留当前稿",
        async () => {
          await flush();
          await api("restore", { id: k });
          await reload();
          await load(id());
        },
      );
      break;
    }
    case "image": {
      if (!doc) return;
      let data = await api("image");
      if (data)
        replace(p.selectionStart, p.selectionEnd, "\n![图片](" + data + ")\n");
      break;
    }
    case "undo":
    case "redo":
      p.focus();
      document.execCommand(a);
      break;
    case "line":
      replace(p.selectionStart, p.selectionEnd, "\n\n---\n\n");
      break;
    case "format":
      format(+k);
      break;
    case "preview":
      preview = !preview;
      $(".markdown").hidden = !preview;
      root.classList.toggle("preview", preview);
      metrics();
      break;
    case "templates":
      modal(
        "技术文档",
        Object.keys(home.templates)
          .map((t) => b("template", t, "FileText", t, "wide"))
          .join("") + b("import", "导入 Markdown", "Upload"),
      );
      break;
    case "template":
      await add(k, home.templates[k]);
      dialog.close();
      break;
    case "contest":
      contest();
      break;
    case "saveBrief":
      await saveBrief(formData());
      toast("要求已保存");
      break;
    case "check": {
      let [num, issues] = await api("check", {
        brief: formData(),
        text: text(),
      });
      toast(num + " 字 · " + (issues.join("，") || "字数和用词符合要求"));
      break;
    }
    case "ai":
      await run();
      break;
    case "cancel": {
      let token = job;
      job = "";
      await api("cancel", { id: token });
      await side();
      toast("已停止接收结果");
      break;
    }
    case "result":
      review(result, { id, text, api, reload, flush, replace });
      break;
    case "alternate":
      if (book.work.id !== result.wid) throw Error("请先返回原作品");
      await add("AI 备选", result.answer);
      dialog.close();
      break;
    case "copy": {
      let t = document.createElement("textarea");
      dialog.append(t);
      t.value = result.answer;
      t.select();
      document.execCommand("copy");
      t.remove();
      toast("已复制");
      break;
    }
    case "find":
      await flush();
      modal(
        "搜索与替换",
        f("q", "搜索正文和资料") +
          f("r", "替换为") +
          b("nextHit", "查找下一处") +
          b("oneHit", "替换当前") +
          '<p id="match"></p>' +
          b("replace", "替换本章全部") +
          b("all", "替换全书") +
          '<div id="hits"></div>',
        "搜索",
        async (d) => {
          $("#hits").innerHTML =
            (await api("search", { query: d.q }))
              .map((x) =>
                b(
                  x.kind === "note" ? "note" : "chapter",
                  x.title + " · " + x.excerpt,
                  "Search",
                  x.id,
                  "wide",
                ),
              )
              .join("") || "未找到";
          return false;
        },
      );
      break;
    case "nextHit":
    case "oneHit": {
      let { q, r } = formData();
      if (!q || !doc) throw Error("请填写搜索词并打开章节");
      if (
        a === "oneHit" &&
        text().slice(p.selectionStart, p.selectionEnd) === q
      ) {
        await flush();
        await api("snapshot", { reason: "单处替换前" });
        p.setRangeText(r, p.selectionStart, p.selectionEnd, "end");
        changed();
        await flush();
      }
      let i = text().indexOf(q, p.selectionEnd);
      if (i < 0) i = text().indexOf(q);
      if (i >= 0) p.setSelectionRange(i, i + q.length);
      $("#match").textContent =
        i < 0
          ? "本章无匹配"
          : "第 " +
            (i + 1) +
            " 位 · " +
            text().slice(Math.max(0, i - 15), i + q.length + 15);
      break;
    }
    case "replace":
    case "all": {
      let { q, r } = formData();
      if (!q) return;
      modal(
        "确认替换",
        `将${a === "all" ? "全书" : "本章"}中的「${h(q)}」替换为「${h(r)}」，操作前会保留快照。`,
        "替换",
        async () => {
          await flush();
          let num = await api("replace", { q, r, all: a === "all" });
          await reload();
          await load(id());
          toast("替换了 " + num + " 处");
        },
      );
      break;
    }
  }
}
document.addEventListener("pointerdown", (e) => {
  if (e.target.closest(".sheet,.center footer"))
    root.classList.remove(
      ...(innerWidth <= 870
        ? ["showLeft", "showRight"]
        : innerWidth <= 1060
          ? ["showRight"]
          : []),
    );
});
window.saveNow = flush;
window.yumoBack = () => {
  if (dialog.open) dialog.close();
  else if (root.matches(".showLeft,.showRight,.focus"))
    root.classList.remove("showLeft", "showRight", "focus");
  else if (preview) act("preview");
  else if (book) act("home");
  else window.Mobile?.leave();
};
document.addEventListener("contextmenu", (e) => {
  const node = e.target.closest(".cover");
  if (node) {
    e.preventDefault();
    editBook(home.works.find((w) => w.id === node.dataset.id));
  }
});
document.addEventListener("click", (e) => {
  const el = e.target.closest("[data-a]");
  if (!el || el.busy) return;
  el.busy = true;
  act(el.dataset.a, el.dataset.id, el).finally(() => (el.busy = false));
});
document.addEventListener("keydown", (e) => {
  if (dialog.open || !book) return;
  if (e.key === "Escape")
    root.classList.remove("focus", "showLeft", "showRight");
  if (!e.ctrlKey) return;
  let k = e.key.toLowerCase();
  if (["s", "b", "i", "f"].includes(k)) {
    e.preventDefault();
    if (k === "s") flush();
    else if (k === "f") act("find");
    else format(k === "b" ? 1 : 2);
  }
});
window.addEventListener("pywebviewready", async () => {
  Object.assign(ls, await api("preferences"));
  ready = true;
  theme();
  await shelf();
});
