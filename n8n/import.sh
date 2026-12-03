#!/bin/sh
# Imports the credentials (from the environment) and the workflows of this repository into n8n.
# Run by the one-shot `n8n-setup` service, after n8n has started once (it creates its key). Re-importing overwrites the
# workflow edited in the interface: export it first.
set -eu
umask 077
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT

OUT="$out" node <<'JS'
const fs = require("fs");
const need = (name, pattern) => {
  const value = process.env[name] ?? "";
  if (!pattern.test(value) || value.includes("change-me")) {
    console.error(`${name} is missing or invalid in .env`);
    process.exit(1);
  }
  return value;
};
const secret = /^[\w-]{32,}$/;
const header = (id, name, token) => ({
  id, name, type: "httpHeaderAuth", data: { name: "Authorization", value: `Bearer ${token}` },
});
need("N8N_ENCRYPTION_KEY", /^.{32,}$/); // protects the four credentials below
const tokens = ["N8N_WEBHOOK_TOKEN", "OPENCLAW_HOOKS_TOKEN", "AGENT_TOKEN_N8N"];
if (new Set(tokens.map((name) => process.env[name])).size !== tokens.length) {
  console.error(`${tokens.join(", ")} must all be different`);
  process.exit(1);
}
const credentials = [
  header("cvWebhookIn00001", "API -> n8n (webhook)", need("N8N_WEBHOOK_TOKEN", secret)),
  header("openclawHook0001", "n8n -> OpenClaw (hook)", need("OPENCLAW_HOOKS_TOKEN", secret)),
  header("backendApiRead01", "n8n -> API (lecture)", need("AGENT_TOKEN_N8N", secret)),
  {
    id: "telegramNotify01", name: "Telegram (notification)", type: "telegramApi",
    data: {
      accessToken: need("TELEGRAM_BOT_TOKEN", /^\S+$/),
      baseUrl: process.env.TELEGRAM_BASE_URL || "https://api.telegram.org",
    },
  },
];
const chatId = need("TELEGRAM_ALLOWED_USER_ID", /^\d+$/);
const out = process.env.OUT;
fs.writeFileSync(`${out}/credentials.json`, JSON.stringify(credentials));
fs.mkdirSync(`${out}/workflows`);
for (const file of fs.readdirSync("/setup/workflows").filter((f) => f.endsWith(".json"))) {
  const text = fs.readFileSync(`/setup/workflows/${file}`, "utf8");
  fs.writeFileSync(`${out}/workflows/${file}`, text.replaceAll("__TELEGRAM_CHAT_ID__", chatId));
}
JS

n8n import:credentials --input="$out/credentials.json"
n8n import:workflow --separate --input="$out/workflows"
n8n publish:workflow --id=cvReceived000001
