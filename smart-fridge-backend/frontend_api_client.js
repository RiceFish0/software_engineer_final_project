// 放在 React 專案的 src/api.js
const API_BASE = "http://localhost:8000/api";

export const api = {
  // FR-B 庫存 CRUD
  async getInventory() {
    const res = await fetch(`${API_BASE}/inventory`);
    return res.json();
  },
  async addInventoryItem(item) {
    const res = await fetch(`${API_BASE}/inventory`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(item),
    });
    return res.json();
  },
  async batchAddInventory(items) {
    const res = await fetch(`${API_BASE}/inventory/batch`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(items),
    });
    return res.json();
  },
  async deleteInventoryItem(id) {
    const res = await fetch(`${API_BASE}/inventory/${id}`, { method: "DELETE" });
    return res.json();
  },
  async resetInventory() {
    const res = await fetch(`${API_BASE}/inventory/reset?confirm=true`, {
      method: "DELETE",
    });
    return res.json();
  },

  // FR-A 拍照上傳與輪詢結果
  async uploadPhoto(file) {
    const formData = new FormData();
    formData.append("file", file);
    const res = await fetch(`${API_BASE}/scan`, {
      method: "POST",
      body: formData,
    });
    return res.json(); // 回傳 { job_id, status }
  },
  async getScanResult(jobId) {
    const res = await fetch(`${API_BASE}/scan/${jobId}`);
    return res.json();
  },

  // FR-C & FR-D 啟動 Pipes & Filters 低碳食譜管線
  async generateRecipe({ maxPrepTime = 20, allowedTools = ["平底鍋", "微波爐", "電鍋"], simulateHallucination = false, geminiApiKey = typeof localStorage !== "undefined" ? localStorage.getItem("gemini_api_key") || "" : "" } = {}) {
    const res = await fetch(`${API_BASE}/recipes/generate`, {
      method: "POST",
      headers: { "Content-Type": "application/json",
        ...(geminiApiKey.trim() ? { "X-Gemini-API-Key": geminiApiKey.trim() } : {}) },
      body: JSON.stringify({
        max_prep_time: maxPrepTime,
        allowed_tools: allowedTools,
        simulate_hallucination: simulateHallucination,
      }),
    });
    return res.json();
  },

  async completeRecipe(recipeId) {
    const res = await fetch(`${API_BASE}/recipes/${recipeId}/complete`, { method: "POST" });
    return res.json();
  },

  // FR-E 家庭成員與異常通報
  async getMembers() {
    const res = await fetch(`${API_BASE}/family/members`);
    return res.json();
  },
  async getAnomalies() {
    const res = await fetch(`${API_BASE}/anomalies`);
    return res.json();
  },
  async reportAnomaly(payload) {
    const res = await fetch(`${API_BASE}/anomalies`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return res.json();
  },
  async getStats() {
    const res = await fetch(`${API_BASE}/stats`);
    return res.json();
  },
};

