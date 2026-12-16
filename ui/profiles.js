import { btn as b, field as f, modal, toast } from "./view";
export async function profiles(api, key) {
  let { active, items } = await api("profiles"),
    p = items.find((x) => x.id === (key || active)) || {
      name: "新配置",
      base_url: "https://api.openai.com/v1",
      temperature: 0.5,
      max_tokens: 4000,
    };
  modal(
    "AI 设置",
    items
      .map((x) =>
        b(
          "profile",
          (x.id === active ? "● " : "") + x.name,
          "",
          x.id,
          x.id === p.id ? "chosen" : "",
        ),
      )
      .join("") +
      b("profile", "新增", "Plus", "new") +
      f("name", "名称", p.name) +
      f("base_url", "API 地址", p.base_url) +
      f("model", "模型", p.model) +
      f(
        "secret",
        p.saved ? "API Key · 已保存，留空保留原密钥" : "API Key",
        "",
        "password",
      ) +
      `<div class="pair">${f("temperature", "创造性 0–2", p.temperature) + f("max_tokens", "最大输出 Token", p.max_tokens)}</div>` +
      f("style_guide", "通用写作规则", p.style_guide, "area") +
      b("test", "测试当前填写的配置", "Sparkles", p.id || "new") +
      (p.id && items.length > 1
        ? b("removeProfile", "删除配置", "Trash2", p.id)
        : ""),
    "保存并启用",
    async ({ secret, ...fields }) => {
      secret = secret.trim();
      for (const k of ["model", "base_url", "name"])
        fields[k] = fields[k].trim();
      if (p.saved && !secret && fields.base_url !== p.base_url)
        throw Error("修改地址后需重新填写密钥");
      if (
        !fields.model.trim() ||
        !fields.name.trim() ||
        !/^https?:\/\/\S+$/.test(fields.base_url) ||
        !(+fields.temperature >= 0 && +fields.temperature <= 2) ||
        !Number.isInteger(+fields.max_tokens) ||
        +fields.max_tokens < 1 ||
        (!p.saved && !secret.trim())
      )
        throw Error("请检查地址、模型、密钥及参数");
      await api("profile", { id: p.id, secret, fields });
      const check = await api("profiles");
      if (
        !check.items.some(
          (x) => x.id === check.active && x.saved && x.model === fields.model,
        )
      )
        throw Error("未确认配置写入，请重试");
      toast("已保存并启用 · " + fields.name);
    },
  );
}
