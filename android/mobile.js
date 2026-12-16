import templates from "../build/templates.json";
const callbacks = new Map();
let seq = 0,
  chain = Promise.resolve(),
  state;
const uid = () => crypto.getRandomValues(new Uint32Array(4)).join("-");
window.receive = (id, v, error) => {
  const [ok, bad] = callbacks.get(id);
  callbacks.delete(id);
  error ? bad(Error(error)) : ok(v);
};
const call = (op, data = "") =>
  new Promise((ok, bad) => {
    const id = String(++seq);
    callbacks.set(id, [ok, bad]);
    Mobile.send(id, op, data);
  });
const copy = (x) => JSON.parse(JSON.stringify(x));
const count = (t) =>
  (
    t
      .replace(/!\[[^\]]*\]\(data:image\/[^)]+\)/g, "")
      .match(/[\u3400-\u9fff]|[a-zA-Z0-9]+/g) || []
  ).length;
const now = () => new Date().toISOString();
function day(delta = 0) {
  let d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  d.setDate(d.getDate() - delta);
  return d.toISOString().slice(0, 10);
}
const blank = () => ({
  books: [],
  ideas: [],
  prefs: {},
  flags: { "works.favorites": [], "works.pinned": [] },
  profiles: [
    {
      id: "default",
      name: "默认配置",
      model: "gpt-4.1-mini",
      base_url: "https://api.openai.com/v1",
      temperature: 0.5,
      max_tokens: 3000,
    },
  ],
  active: "default",
});
function check(text, b) {
  const lo = +b.最少字数,
    hi = +b.最多字数,
    n = count(text),
    issues = [];
  if (
    !b.主题.trim() ||
    !Number.isInteger(lo) ||
    !Number.isInteger(hi) ||
    lo < 1 ||
    lo > hi ||
    hi > 20000
  )
    throw Error("请检查主题和字数范围");
  const terms = (k) =>
    b[k]
      .split(/[,，;；\n]/)
      .map((x) => x.trim())
      .filter(Boolean);
  if (n < lo || n > hi) issues.push("字数应为 " + lo + "–" + hi);
  for (let k of terms("必含关键词")) {
    if (terms("禁用词").includes(k)) throw Error("关键词与禁用词冲突");
    if (!text.includes(k)) issues.push("缺少 " + k);
  }
  for (let k of terms("禁用词")) if (text.includes(k)) issues.push("包含 " + k);
  return [n, issues];
}
function seal(v) {
  let s = Mobile.seal(v);
  if (!s) throw Error("系统密钥库不可用");
  return s;
}
const stopped = new Set();
async function ai(d) {
  let t = d.trial,
    p = state.profiles.find((x) => x.id === (t ? t.profileId : state.active));
  if (t && t.base_url !== p?.base_url && !t.secret)
    throw Error("请重新填写密钥");
  let conf = { ...p, ...t },
    sealed = t?.secret ? seal(t.secret) : p?.sealed;
  if (!sealed || !conf.base_url.startsWith("https://"))
    throw Error("请配置 HTTPS 地址和密钥");
  let instruction = d.brief
    ? "按征文要求生成完整文章，只输出标题和正文。" + JSON.stringify(d.brief)
    : d.task + " " + d.instruction;
  if (!t && !d.brief && !["综合点评", "逻辑检查"].includes(d.task))
    instruction += "。只返回修改后的正文。";
  for (let i = 0; i < 2; i++) {
    let body = {
      model: conf.model,
      max_tokens: +conf.max_tokens,
      temperature: +conf.temperature,
      messages: [
        {
          role: "system",
          content:
            "你是中文编辑。" +
            (t ? "" : (conf.style_guide || "") + (d.rules || "")),
        },
        {
          role: "user",
          content: [instruction, d.work, d.chapter, d.context, d.text].join(
            "\n",
          ),
        },
      ],
    };
    let answer = JSON.parse(
      await call("net", JSON.stringify({ url: conf.base_url, sealed, body })),
    ).choices?.[0];
    if (stopped.delete(d.job)) return null;
    let text = answer?.message?.content;
    if (!text || answer.finish_reason === "length")
      throw Error("返回为空或被截断，请检查模型和输出上限");
    if (!d.brief) return text;
    let [n, issues] = check(text, d.brief);
    if (!issues.length || i) return [text, n, issues];
    instruction += "请修正 " + issues.join("，") + "\n" + text;
  }
}
function snapshot(doc, reason) {
  doc.history.unshift({
    id: uid(),
    content: doc.text,
    reason,
    created_at: now(),
  });
  doc.history.length = Math.min(doc.history.length, 40);
}
function chapter(b, d) {
  let item = {
    title: d.title || "第一章",
    id: uid(),
    type: d.type || "chapter",
    parent_id: d.parent || null,
    status: "draft",
    sort_order: b.docs.length,
    text: d.text || "",
    summary: "",
    cursor: 0,
    marks: [],
    history: [],
  };
  b.docs.push(item);
  return item;
}
function create(w) {
  let b = {
    work: {
      title: w.title,
      description: w.description || "",
      category: w.category || "技术文档",
      cover_color: w.cover_color || "#315f62",
      status: "active",
      created_at: now(),
      id: uid(),
    },
    docs: [],
    notes: [],
    daily: {},
    rules: "",
    goal: 1000,
  };
  state.books.unshift(b);
  return b;
}
const live = (b) => b.docs.filter((x) => !x.deleted_at && x.type === "chapter");
function stats(b) {
  let docs = live(b);
  return {
    total: docs.reduce((n, x) => n + count(x.text), 0),
    chapters: docs.length,
    final: docs.filter((x) => x.status === "final").length,
    today: b.daily[day()] || 0,
  };
}
function pack(b) {
  return {
    format: "yumo-backup",
    version: 2,
    work: b.work,
    rules: b.rules,
    goal: b.goal,
    notes: b.notes,
    annotations: b.docs.flatMap((x) =>
      x.marks.map((m) => ({ ...m, document_id: x.id })),
    ),
    documents: b.docs.map(({ marks, history, text, ...x }) => ({
      ...x,
      plain_text: text,
      content: JSON.stringify({ text, tags: {} }),
      word_count: count(text),
    })),
  };
}
function unpack(p) {
  if (p.format !== "yumo-backup" || !Array.isArray(p.documents))
    throw Error("备份格式不正确");
  let b = create(p.work),
    map = new Map(p.documents.map((x) => [x.id, uid()]));
  for (let x of p.documents) {
    let doc = chapter(b, {
      title: x.title,
      type: x.type,
      parent: map.get(x.parent_id),
      text: String(x.plain_text || ""),
    });
    Object.assign(doc, {
      id: map.get(x.id),
      status: x.status,
      summary: x.summary || "",
      sort_order: x.sort_order || 0,
      deleted_at: x.deleted_at,
    });
    doc.marks = (p.annotations || [])
      .filter((m) => m.document_id === x.id)
      .map((m) => ({ ...m, id: uid() }));
  }
  b.notes = (p.notes || []).map((n) => ({
    ...n,
    id: uid(),
    linked_document_id: map.get(n.linked_document_id) || null,
  }));
  b.rules = p.rules || "";
  b.goal = +p.goal || 1000;
  return b.work.id;
}
async function apply(a, d) {
  let s = state,
    b = s.books.find((x) => x.work.id === d.wid),
    key = d.id,
    x = b?.docs.find((x) => x.id === key),
    v;
  switch (a) {
    case "preferences":
      return s.prefs;
    case "preferencesSave":
      s.prefs = d.prefs;
      break;
    case "home":
      return {
        templates,
        ideas: s.ideas,
        prefs: s.flags,
        works: s.books.map((b) => ({
          ...b.work,
          word_count: stats(b).total,
          chapter_count: live(b).length,
        })),
        today: s.books.reduce((n, b) => n + stats(b).today, 0),
      };
    case "flag": {
      let f = s.flags["works." + d.type];
      if (f.includes(d.wid)) f.splice(f.indexOf(d.wid), 1);
      else f.push(d.wid);
      break;
    }
    case "create":
      b = create(d);
      v = chapter(b, { type: "volume", title: "第一卷" });
      chapter(b, {
        title: ["技术文档", "征文模式"].includes(d.category)
          ? d.title
          : "第一章",
        parent: v.id,
      });
      return b.work.id;
    case "editWork":
      Object.assign(b.work, d.fields);
      break;
    case "deleteWork":
      if (b.work.status !== "archived" || d.confirm !== b.work.title)
        throw Error("作品名不匹配");
      s.books.splice(s.books.indexOf(b), 1);
      break;
    case "open":
      return {
        ...b,
        docs: b.docs
          .map(({ marks, text, history, ...doc }) => doc)
          .sort((a, b) => a.sort_order - b.sort_order),
        stats: stats(b),
        trend: Array.from({ length: 7 }, (_, i) => ({
          date: day(6 - i),
          words: b.daily[day(6 - i)] || 0,
        })),
      };
    case "prefs":
      b.rules = d.rules;
      b.goal = Math.max(1, +d.goal || 1000);
      break;
    case "add":
      return chapter(b, d).id;
    case "doc":
      b.last = key;
      s.books.splice(s.books.indexOf(b), 1);
      s.books.unshift(b);
      return { text: x.text, cursor: x.cursor, marks: x.marks };
    case "cursor":
      x.cursor = d.cursor;
      break;
    case "save":
      if (
        x.text !== d.text &&
        x.text &&
        (!x.history.length ||
          Date.now() - Date.parse(x.history[0].created_at) > 300000)
      )
        snapshot(x, "自动版本");
      b.daily[day()] =
        (b.daily[day()] || 0) + Math.max(0, count(d.text) - count(x.text));
      for (let k of ["text", "summary", "title", "status", "cursor"])
        x[k] = d[k];
      break;
    case "snapshot":
      snapshot(x, d.reason);
      break;
    case "history":
      return x.history.map(({ content, ...v }) => v);
    case "versionText":
    case "restore":
      x = b.docs.find((x) => x.history.some((v) => v.id === key));
      v = x.history.find((v) => v.id === key);
      if (a === "versionText") return v.content;
      snapshot(x, "恢复前");
      x.text = v.content;
      break;
    case "move":
      for (let m of d.updates)
        Object.assign(
          b.docs.find((y) => y.id === m.id),
          m,
        );
      break;
    case "rename":
      x.title = d.title;
      break;
    case "trash":
      x.deleted_at = d.restore ? null : now();
      break;
    case "mark":
      x.marks.push({
        id: uid(),
        start_index: String(d.start),
        end_index: String(d.end),
        kind: d.type,
        content: d.content,
        excerpt: d.excerpt,
        done: 0,
      });
      break;
    case "marks":
      return x.marks;
    case "done":
    case "dropMark":
      for (let doc of b.docs) {
        let m = doc.marks.find((m) => m.id === key);
        if (m) {
          if (a === "done") m.done = +d.done;
          else doc.marks.splice(doc.marks.indexOf(m), 1);
        }
      }
      break;
    case "idea":
    case "note": {
      let list = a === "idea" ? s.ideas : b.notes;
      let n = list.find((y) => y.id === key);
      if (!n) {
        n = { id: uid() };
        list.unshift(n);
      }
      Object.assign(
        n,
        d.fields || {
          type: d.type,
          title: d.title,
          tags: d.tags,
          content: d.content,
          linked_document_id: d.link || null,
        },
      );
      break;
    }
    case "dropIdea":
      s.ideas = s.ideas.filter((n) => n.id !== key);
      break;
    case "dropNote":
      b.notes = b.notes.filter((n) => n.id !== key);
      break;
    case "replace": {
      let n = 0;
      if (!d.q) return n;
      for (let doc of live(b))
        if ((d.all || doc === x) && doc.text.includes(d.q)) {
          snapshot(doc, "替换前");
          let chunks = doc.text.split(d.q);
          n += chunks.length - 1;
          doc.text = chunks.join(d.r);
        }
      return n;
    }
    case "search":
      return [...live(b), ...b.notes]
        .filter((y) =>
          [y.text, y.content, y.title, y.tags].join(" ").includes(d.query),
        )
        .map((y) => ({
          kind: y.text == null ? "note" : "document",
          id: y.id,
          title: y.title,
          excerpt: (y.text || y.content || "").slice(0, 36),
        }));
    case "check":
      return check(d.text, d.brief);
    case "profiles":
      return {
        active: s.active,
        items: s.profiles.map(({ sealed, ...p }) => ({
          ...p,
          saved: !!sealed,
        })),
      };
    case "profile": {
      let p = s.profiles.find((x) => x.id === key);
      if (d.remove) {
        if (s.profiles.length === 1) throw Error("请保留一套配置");
        s.profiles = s.profiles.filter((x) => x !== p);
        if (key === s.active) s.active = s.profiles[0].id;
        break;
      }
      if (!d.fields.base_url.startsWith("https://"))
        throw Error("手机端请使用 HTTPS");
      if (!p) {
        p = { id: uid() };
        s.profiles.push(p);
      }
      if (!d.secret && d.fields.base_url !== p.base_url)
        throw Error("请重新填写密钥");
      if (d.secret) p.sealed = seal(d.secret);
      Object.assign(p, d.fields);
      s.active = p.id;
      break;
    }
    case "backup":
    case "export": {
      let fmt = d.format || "json",
        data =
          a === "backup"
            ? JSON.stringify({
                format: "yumo-library",
                books: s.books.map(pack),
                ideas: s.ideas,
              })
            : fmt === "json"
              ? JSON.stringify(pack(b))
              : fmt === "md"
                ? d.text
                : live(b)
                    .map((x) => x.title + "\n" + x.text)
                    .join("\n\n");
      return !!(await call(
        "write",
        JSON.stringify({
          data,
          name: (b?.work.title || "羽墨书房") + "." + fmt,
          mime: fmt === "json" ? "application/json" : "text/plain",
        }),
      ));
    }
    case "image":
      return call("image");
    case "import": {
      let text = (await call("read")).replace(/^\uFEFF/, "");
      if (!text) return null;
      if (!d.material && text.trimStart().startsWith("{")) {
        let p = JSON.parse(text);
        if (p.format === "yumo-library") {
          let ids = p.books.map(unpack);
          s.ideas.push(...p.ideas.map((n) => ({ ...n, id: uid() })));
          return { library: true, wid: ids[0] };
        }
        if (p.format === "yumo-backup") return { wid: unpack(p) };
      }
      return { title: "导入文稿", text };
    }
    default:
      throw Error("未知操作 " + a);
  }
}
const reads = new Set(
  "preferences home open history versionText marks search profiles check export backup image".split(
    " ",
  ),
);
function request(a, d) {
  if (a === "ai") return ai(d).then((value) => ({ value }));
  if (a === "cancel") {
    stopped.add(d.id);
    return Promise.resolve({});
  }
  let task = chain.then(async () => {
    if (!state) {
      let data = await call("load");
      state = data ? JSON.parse(data) : blank();
    }
    let before = reads.has(a) ? null : JSON.stringify(state);
    try {
      let v = await apply(a, copy(d));
      if (before !== null) {
        const data = JSON.stringify(state);
        if (data !== before) await call("store", data);
      }
      return { value: v === undefined ? null : copy(v) };
    } catch (e) {
      if (before !== null) state = JSON.parse(before);
      throw e;
    }
  });
  chain = task.catch(() => {});
  return task;
}
window.pywebview = { api: { request } };
window.dispatchEvent(new Event("pywebviewready"));
