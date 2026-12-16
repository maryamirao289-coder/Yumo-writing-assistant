import { diffChars } from "diff";
import { btn as b, esc as h, modal } from "./view";
export function review(result, { id, text, api, reload, flush, replace }) {
  let { source, answer, task, key, original, start, end, wid } = result;
  let analysis = ["综合点评", "逻辑检查"].includes(task);
  let parts = diffChars(source, answer, {
    timeout: 180,
    maxEditLength: 1800,
  }) || [
    { removed: true, value: source },
    { added: true, value: answer },
  ];
  let chunks = [];
  for (let p of parts) {
    if (p.added && chunks.at(-1)?.removed) {
      chunks.at(-1).newText = p.value;
      continue;
    }
    chunks.push(p);
  }
  const html = chunks
    .map((x, i) =>
      x.added || x.removed
        ? `<label class="diff"><input type="checkbox" checked name="${i}"><del>${h(x.removed ? x.value : "")}</del><ins>${h(x.added ? x.value : x.newText)}</ins></label>`
        : h(x.value),
    )
    .join("");
  modal(
    task,
    `<div class="review">${analysis ? h(answer) : html}</div>` +
      b("alternate", "另存为章节", "Plus") +
      b("copy", "复制结果"),
    analysis ? "保存到资料" : "应用勾选修改",
    async (data) => {
      if (analysis) {
        await api("note", {
          wid,
          id: null,
          title: "AI · " + task,
          content: answer,
          tags: "AI",
          type: "reference",
          link: key,
        });
        await reload();
        return;
      }
      if (id() !== key || text() !== original)
        throw Error("原稿已变化，请另存或重新生成");
      await flush();
      await api("snapshot", { reason: "应用 AI 前" });
      replace(
        start,
        end,
        chunks
          .map((x, i) =>
            x.added
              ? data[i]
                ? x.value
                : ""
              : x.removed
                ? data[i]
                  ? x.newText || ""
                  : x.value
                : x.value,
          )
          .join(""),
      );
      await flush();
    },
  );
}
