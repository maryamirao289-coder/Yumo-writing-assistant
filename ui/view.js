import {
  createElement,
  Feather,
  Library,
  Archive,
  Star,
  Lightbulb,
  Settings,
  Sun,
  Moon,
  Plus,
  Search,
  PanelLeft,
  PanelRight,
  Undo2,
  Redo2,
  BookOpen,
  Ellipsis,
  Pin,
  Download,
  Upload,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  History,
  ChartColumn,
  NotebookPen,
  Maximize,
  Minimize,
  Eye,
  Check,
  X,
  LayoutGrid,
  BookMarked,
  FileText,
  ClipboardList,
  Timer,
  Trash2,
} from "lucide";
import { marked } from "marked";
import DOMPurify from "dompurify";
const icons = {
  Feather,
  Library,
  Archive,
  Star,
  Lightbulb,
  Settings,
  Sun,
  Moon,
  Plus,
  Search,
  PanelLeft,
  PanelRight,
  Undo2,
  Redo2,
  BookOpen,
  Ellipsis,
  Pin,
  Download,
  Upload,
  ChevronLeft,
  ChevronRight,
  Sparkles,
  History,
  ChartColumn,
  NotebookPen,
  Maximize,
  Minimize,
  Eye,
  Check,
  X,
  LayoutGrid,
  BookMarked,
  FileText,
  ClipboardList,
  Timer,
  Trash2,
};
export const icon = (k) => (icons[k] ? createElement(icons[k]).outerHTML : "");
export const $ = (q) => document.querySelector(q);
export const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll('"', "&quot;")
    .replaceAll(">", "&gt;");
export const btn = (
  action,
  label = "",
  symbol = "",
  id = "",
  cls = "",
  tip = "",
) =>
  `<button class="${cls}" data-a="${action}" data-id="${esc(id)}" title="${esc(tip || label || symbol)}">${icon(symbol)}${esc(label)}</button>`;
export const field = (name, label, v = "", type = "text") =>
  `<label>${label}${type === "area" ? `<textarea name="${esc(name)}">${esc(v)}</textarea>` : `<input type="${type}" name="${esc(name)}" value="${esc(v)}">`}</label>`;
export const select = (name, options, v) =>
  `<select name="${esc(name)}">${options.map((o) => `<option ${o === v ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (
    node.tagName === "IMG" &&
    !/^data:image\/(png|jpeg|gif|webp);base64,/i.test(
      node.getAttribute("src") || "",
    )
  )
    node.remove();
});
export const md = (src) =>
  DOMPurify.sanitize(marked.parse(src), {
    USE_PROFILES: { html: true },
    FORBID_TAGS: [
      "style",
      "form",
      "button",
      "input",
      "iframe",
      "object",
      "video",
      "audio",
      "source",
    ],
    FORBID_ATTR: ["href", "srcset", "id", "name", "style", "class"],
    ALLOW_DATA_ATTR: false,
  });
let timer;
export function toast(t) {
  clearTimeout(timer);
  ($("dialog").open ? $("dialog") : document.body).append($("output"));
  $("output").textContent = t;
  $("output").className = "on";
  timer = setTimeout(() => ($("output").className = ""), 3800);
}
export function modal(title, body, save = "", submit = null) {
  const d = $("dialog");
  document.body.append($("output"));
  d.innerHTML = `<form><header><h2>${esc(title)}</h2><button type="button" data-a="close">${icon("X")}</button></header><section>${body}</section>${save ? `<footer><button class="primary">${save}</button></footer>` : ""}</form>`;
  d.querySelectorAll("[data-a]").forEach((b) => (b.type = "button"));
  d.querySelector("form").onsubmit = async (e) => {
    e.preventDefault();
    let form = e.currentTarget;
    if (!submit || form.busy) return;
    form.busy = true;
    try {
      let result = await submit(Object.fromEntries(new FormData(form)));
      if (result !== false && d.contains(form)) d.close();
    } catch (err) {
      toast(err.message);
    } finally {
      form.busy = false;
    }
  };
  d.onclose = () => {
    if (!d.open) {
      document.body.append($("output"));
      d.replaceChildren();
    }
  };
  if (!d.open) d.showModal();
}
export function landscape(n) {
  let id = "m" + n;
  return `<svg class="art" viewBox="0 0 360 174" preserveAspectRatio="none">
 <defs><linearGradient id="${id}" x2="0" y2="1"><stop stop-color="#fff" stop-opacity=".05"/><stop offset="1" stop-color="#fff" stop-opacity=".42"/></linearGradient></defs>

 ${[0, 1, 2, 3].map((i) => `<path fill="${i === 3 ? "#142e30" : "url(#" + id + ")"}" opacity="${i === 3 ? 0.44 : 1}" d="M0 174 ${Array.from({ length: 121 }, (_, x) => `L${3 * x} ${(98 + i * 19 + Math.sin(x / 15 + n + i) * 19 + Math.sin(x / 6 + i) * 6 + Math.sin(x * 5 + i) * 0.56 - 22 * Math.exp(-((x - 91) ** 2) / 320)).toFixed(1)}`).join("")} V174Z"/>`).join("")}
 <path d="M222 56q5 -1 8 3q2 -5 7 -6m-30 12q4 0 6 3q1 -4 5 -5" fill="none" stroke="#fff" opacity=".72"/></svg>`;
}
