import React, { useState, useEffect, useCallback, useRef } from "react";
import ShoppingList from "./ShoppingList";
import {
  Refrigerator,
  Camera,
  ChefHat,
  Users,
  AlertTriangle,
  Plus,
  Trash2,
  RefreshCw,
  CheckCircle2,
  XCircle,
  ShieldAlert,
  ShieldCheck,
  Leaf,
  Clock,
  Upload,
  Sparkles,
  BookOpen,
  Wifi,
  WifiOff,
  RotateCcw,
  Flag,
  Minus,
  KeyRound,
  ShoppingCart,
} from "lucide-react";

const API_BASE = "http://localhost:8000/api";

const CATEGORIES = [
  "肉類",
  "葉菜類",
  "乳製品",
  "豆製品",
  "蛋類",
  "海鮮",
  "水果",
  "根莖類",
  "醬料",
  "其他",
];

const ALLERGEN_OPTIONS = [
  "小麥",
  "蛋",
  "牛奶",
  "甲殼類",
  "花生",
  "堅果",
  "大豆",
  "魚類",
  "芝麻",
];

const TOOL_OPTIONS = ["平底鍋", "微波爐", "電鍋"];

export default function App() {
  const [activeTab, setActiveTab] = useState("inventory");
  const [backendOnline, setBackendOnline] = useState(null);
  const [geminiEnvConfigured, setGeminiEnvConfigured] = useState(false);
  const [toast, setToast] = useState(null);

  // 後端資料狀態 (來自 SQLite)
  const [inventory, setInventory] = useState([]);
  const [alertDays, setAlertDays] = useState(3);
  const [stats, setStats] = useState({
    family_name: "太子家庭群組",
    inventory_count: 0,
    carbon_saved_kg: 0,
    carbon_goal_kg: 1200,
    progress_percent: 0,
  });
  const [members, setMembers] = useState([]);
  const [anomalies, setAnomalies] = useState([]);
  const [recipeHistory, setRecipeHistory] = useState([]);
  const [references, setReferences] = useState(null);

  // FR-B 新增食材 / 異常通報 / 一鍵重置 Modal 狀態
  const [showAddModal, setShowAddModal] = useState(false);
  const [newItem, setNewItem] = useState({
    name: "",
    category: "葉菜類",
    quantity: 1,
    unit: "份",
    expiry_date: "",
    note: "",
  });
  const [showResetModal, setShowResetModal] = useState(false);
  const [anomalyModalItem, setAnomalyModalItem] = useState(null);
  const [anomalyDesc, setAnomalyDesc] = useState("實際數量與系統不符");
  const [anomalyReporter, setAnomalyReporter] = useState("媽媽 (主廚)");

  // FR-A 拍照盤點狀態
  const fileInputRef = useRef(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [scanJob, setScanJob] = useState(null);
  const [scanCandidates, setScanCandidates] = useState([]);
  const [isScanning, setIsScanning] = useState(false);
  const [geminiApiKey, setGeminiApiKey] = useState(
    () => localStorage.getItem("gemini_api_key") || ""
  );
  const [showApiKeyBox, setShowApiKeyBox] = useState(false);

  // FR-C & FR-D 食譜管線狀態
  const [maxPrepTime, setMaxPrepTime] = useState(20);
  const [allowedTools, setAllowedTools] = useState(["平底鍋", "微波爐", "電鍋"]);
  const [simulateHallucination, setSimulateHallucination] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [pipelineResult, setPipelineResult] = useState(null);
  const [completingRecipeId, setCompletingRecipeId] = useState(null);
  const [deferredRecipeId, setDeferredRecipeId] = useState(null);

  // FR-E 新增成員狀態
  const [showAddMember, setShowAddMember] = useState(false);
  const [newMemberName, setNewMemberName] = useState("");
  const [newMemberRole, setNewMemberRole] = useState("成員");
  const [newMemberAllergens, setNewMemberAllergens] = useState([]);
  const [newMemberPref, setNewMemberPref] = useState("");

  const showToast = useCallback((message, type = "success") => {
    setToast({ message, type });
    setTimeout(() => setToast(null), 3200);
  }, []);

  // 載入所有後端資料
  const refreshAll = useCallback(async () => {
    try {
      const healthRes = await fetch(`${API_BASE}/health`);
      if (!healthRes.ok) throw new Error("Backend offline");
      setBackendOnline(true);
      const health = await healthRes.json();
      setGeminiEnvConfigured(Boolean(health.gemini_env_configured));

      const [invRes, statsRes, memRes, anoRes, histRes, refRes] =
        await Promise.all([
          fetch(`${API_BASE}/inventory`).then((r) => r.json()),
          fetch(`${API_BASE}/stats`).then((r) => r.json()),
          fetch(`${API_BASE}/family/members`).then((r) => r.json()),
          fetch(`${API_BASE}/anomalies`).then((r) => r.json()),
          fetch(`${API_BASE}/recipes/history`).then((r) => r.json()),
          fetch(`${API_BASE}/references`).then((r) => r.json()),
        ]);

      setInventory(invRes.items || []);
      setAlertDays(invRes.alert_days ?? 3);
      setStats(statsRes);
      setMembers(memRes || []);
      setAnomalies(anoRes || []);
      setRecipeHistory(histRes || []);
      setReferences(refRes);
    } catch (err) {
      setBackendOnline(false);
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  // ================= FR-B 庫存操作 =================

  const handleAddItem = async (e) => {
    e.preventDefault();
    if (!newItem.name.trim()) return;
    try {
      const payload = {
        name: newItem.name.trim(),
        category: newItem.category,
        quantity: Number(newItem.quantity) || 1,
        unit: newItem.unit || "份",
        expiry_date: newItem.expiry_date || null,
        note: newItem.note,
      };
      const res = await fetch(`${API_BASE}/inventory`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error();
      setShowAddModal(false);
      setNewItem({
        name: "",
        category: "葉菜類",
        quantity: 1,
        unit: "份",
        expiry_date: "",
        note: "",
      });
      await refreshAll();
      showToast("已新增食材並寫入 SQLite 資料庫");
    } catch {
      showToast("新增失敗，請確認後端已啟動", "error");
    }
  };

  const handleAdjustQuantity = async (item, delta) => {
    const nextQty = Math.max(0, Number((item.quantity + delta).toFixed(1)));
    if (nextQty === 0) {
      await handleDeleteItem(item.id, item.name);
      return;
    }
    try {
      await fetch(`${API_BASE}/inventory/${item.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantity: nextQty }),
      });
      await refreshAll();
    } catch {
      showToast("更新數量失敗", "error");
    }
  };

  const handleDeleteItem = async (id, name) => {
    try {
      await fetch(`${API_BASE}/inventory/${id}`, { method: "DELETE" });
      await refreshAll();
      showToast(`已移除「${name}」`);
    } catch {
      showToast("刪除失敗", "error");
    }
  };

  const handleResetInventory = async () => {
    try {
      const response = await fetch(`${API_BASE}/inventory/reset?confirm=true`, {
        method: "DELETE",
      });
      if (!response.ok) {
        throw new Error(`重置庫存失敗 (HTTP ${response.status})`);
      }
      await refreshAll();
      setShowResetModal(false);
      showToast("已清空全部庫存");
    } catch (error) {
      showToast(error.message || "重置失敗，請確認後端已啟動", "error");
    }
  };

  const handleSubmitAnomaly = async (e) => {
    e.preventDefault();
    if (!anomalyModalItem) return;
    try {
      await fetch(`${API_BASE}/anomalies`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reporter: anomalyReporter,
          item_name: anomalyModalItem.name,
          description: anomalyDesc,
        }),
      });
      setAnomalyModalItem(null);
      setAnomalyDesc("實際數量與系統不符");
      await refreshAll();
      showToast("已記錄庫存異常通報");
    } catch {
      showToast("通報失敗", "error");
    }
  };

  // ================= FR-A 拍照上傳與非同步輪詢 =================

  const startPhotoUpload = async (file) => {
    setPreviewUrl(URL.createObjectURL(file));
    setIsScanning(true);
    setScanCandidates([]);
    setScanJob(null);

    try {
      const formData = new FormData();
      formData.append("file", file);
      if (geminiApiKey.trim()) {
        formData.append("gemini_api_key", geminiApiKey.trim());
      }

      const uploadRes = await fetch(`${API_BASE}/scan`, {
        method: "POST",
        body: formData,
      });
      if (!uploadRes.ok) throw new Error();
      const jobInfo = await uploadRes.json();
      setScanJob(jobInfo);

      // 輪詢非同步任務狀態
      const poll = setInterval(async () => {
        try {
          const statusRes = await fetch(`${API_BASE}/scan/${jobInfo.job_id}`);
          const data = await statusRes.json();
          setScanJob(data);
          if (data.status === "completed") {
            clearInterval(poll);
            setIsScanning(false);
            setScanCandidates(
              (data.items || []).map((it, idx) => ({
                ...it,
                _key: idx,
                confirmed: !it.needs_review,
              }))
            );
            if (data.error_message) {
              showToast(data.error_message, "error");
            } else {
              showToast(
                `辨識完成（耗時 ${(data.elapsed_ms / 1000).toFixed(2)} 秒），請確認辨識結果`
              );
            }
          }
        } catch {
          clearInterval(poll);
          setIsScanning(false);
          showToast("輪詢辨識結果失敗", "error");
        }
      }, 450);
    } catch {
      setIsScanning(false);
      showToast("上傳照片失敗，請確認後端已啟動", "error");
    }
  };

  const handleFileChange = (e) => {
    const file = e.target.files?.[0];
    if (file) startPhotoUpload(file);
  };

  // 產生一張擬真冰箱內部插圖（純圖像＋光影反光與結霜效果，不含假文字標籤）
  const handleLoadDemoPhoto = () => {
    const canvas = document.createElement("canvas");
    canvas.width = 640;
    canvas.height = 460;
    const ctx = canvas.getContext("2d");

    // 冰箱內壁冷白光漸層
    const bg = ctx.createLinearGradient(0, 0, 0, 460);
    bg.addColorStop(0, "#eef6f9");
    bg.addColorStop(0.5, "#f8fafc");
    bg.addColorStop(1, "#e2e8f0");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, 640, 460);

    // 冰箱外框陰影
    ctx.strokeStyle = "#94a3b8";
    ctx.lineWidth = 14;
    ctx.strokeRect(7, 7, 626, 446);

    // 頂部 LED 燈條
    ctx.fillStyle = "#ffffff";
    ctx.shadowColor = "#bae6fd";
    ctx.shadowBlur = 18;
    ctx.fillRect(180, 18, 280, 10);
    ctx.shadowBlur = 0;

    // 玻璃層板（含厚度與反光）
    const drawShelf = (y) => {
      ctx.fillStyle = "rgba(186, 230, 253, 0.45)";
      ctx.fillRect(20, y, 600, 12);
      ctx.fillStyle = "#cbd5e1";
      ctx.fillRect(20, y + 10, 600, 4);
    };
    drawShelf(168);
    drawShelf(318);

    // === 第一層左：半顆高麗菜（多層葉片＋葉脈）===
    ctx.save();
    ctx.translate(150, 118);
    // 外層深綠葉
    ctx.fillStyle = "#4ade80";
    ctx.beginPath();
    ctx.ellipse(0, 0, 62, 46, -0.1, 0, Math.PI * 2);
    ctx.fill();
    // 中層淡綠葉
    ctx.fillStyle = "#86efac";
    ctx.beginPath();
    ctx.ellipse(4, 2, 48, 35, 0.1, 0, Math.PI * 2);
    ctx.fill();
    // 內層淺黃綠切面
    ctx.fillStyle = "#dcfce7";
    ctx.beginPath();
    ctx.ellipse(6, 4, 34, 24, 0, 0, Math.PI * 2);
    ctx.fill();
    // 葉脈紋理
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    ctx.moveTo(6, 26);
    ctx.quadraticCurveTo(2, 4, -18, -14);
    ctx.moveTo(6, 26);
    ctx.quadraticCurveTo(10, 4, 26, -10);
    ctx.moveTo(6, 26);
    ctx.lineTo(6, -16);
    ctx.stroke();
    ctx.restore();

    // 第一層右：番茄與鮮奶瓶（增加真實冰箱豐富度）
    ctx.fillStyle = "#ffffff";
    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 2;
    ctx.fillRect(465, 55, 68, 110);
    ctx.strokeRect(465, 55, 68, 110);
    ctx.fillStyle = "#38bdf8";
    ctx.fillRect(465, 88, 68, 42);
    ctx.fillStyle = "#0284c7";
    ctx.fillRect(482, 42, 34, 13);

    // === 第二層中：保鮮膜包裹的鮭魚片（含橘粉紋理＋保鮮膜高光反光）===
    ctx.save();
    ctx.translate(310, 268);
    // 白色保麗龍托盤
    ctx.fillStyle = "#f1f5f9";
    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.roundRect(-105, -36, 210, 74, 14);
    ctx.fill();
    ctx.stroke();
    // 鮭魚本體
    ctx.fillStyle = "#fb923c";
    ctx.beginPath();
    ctx.moveTo(-78, 12);
    ctx.quadraticCurveTo(-55, -24, 65, -20);
    ctx.quadraticCurveTo(85, -4, 72, 22);
    ctx.quadraticCurveTo(0, 26, -78, 12);
    ctx.fill();
    // 白色油脂條紋
    ctx.strokeStyle = "rgba(255,255,255,0.75)";
    ctx.lineWidth = 3;
    for (let x = -50; x <= 55; x += 18) {
      ctx.beginPath();
      ctx.moveTo(x, -16);
      ctx.quadraticCurveTo(x + 8, 2, x - 4, 20);
      ctx.stroke();
    }
    // 保鮮膜反光斜帶（模擬邊界案例）
    const glare = ctx.createLinearGradient(-100, -40, 100, 40);
    glare.addColorStop(0, "rgba(255,255,255,0.05)");
    glare.addColorStop(0.45, "rgba(255,255,255,0.65)");
    glare.addColorStop(0.55, "rgba(255,255,255,0.15)");
    glare.addColorStop(1, "rgba(255,255,255,0.05)");
    ctx.fillStyle = glare;
    ctx.beginPath();
    ctx.roundRect(-105, -36, 210, 74, 14);
    ctx.fill();
    ctx.restore();

    // === 第三層右：結霜保鮮盒裝板豆腐（半透明盒＋水珠結霜質感）===
    ctx.save();
    ctx.translate(455, 385);
    // 豆腐塊
    ctx.fillStyle = "#fefce8";
    ctx.strokeStyle = "#e2e8f0";
    ctx.lineWidth = 2;
    ctx.fillRect(-52, -26, 104, 64);
    ctx.strokeRect(-52, -26, 104, 64);
    // 切塊線
    ctx.beginPath();
    ctx.moveTo(0, -26);
    ctx.lineTo(0, 38);
    ctx.moveTo(-52, 6);
    ctx.lineTo(52, 6);
    ctx.stroke();
    // 半透明結霜盒蓋
    ctx.fillStyle = "rgba(224, 242, 254, 0.58)";
    ctx.strokeStyle = "#93c5fd";
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.roundRect(-72, -38, 144, 86, 12);
    ctx.fill();
    ctx.stroke();
    // 水珠與結霜點
    ctx.fillStyle = "rgba(255,255,255,0.85)";
    const drops = [
      [-48, -20, 4], [-22, -8, 3], [15, -22, 5], [40, -5, 3.5],
      [-35, 18, 4.5], [8, 14, 3], [46, 22, 4], [-10, 28, 3.5],
    ];
    drops.forEach(([dx, dy, r]) => {
      ctx.beginPath();
      ctx.arc(dx, dy, r, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.restore();

    // 第三層左：雞蛋盒裝飾
    for (let i = 0; i < 4; i++) {
      ctx.fillStyle = "#fde68a";
      ctx.strokeStyle = "#d97706";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.ellipse(90 + i * 38, 400, 15, 21, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    canvas.toBlob((blob) => {
      if (blob) {
        const demoFile = new File([blob], "demo_fridge_photo.png", {
          type: "image/png",
        });
        startPhotoUpload(demoFile);
      }
    }, "image/png");
  };

  const updateCandidate = (idx, field, value) => {
    setScanCandidates((prev) =>
      prev.map((item, i) => (i === idx ? { ...item, [field]: value } : item))
    );
  };

  const removeCandidate = (idx) => {
    setScanCandidates((prev) => prev.filter((_, i) => i !== idx));
  };

  const handleCommitCandidates = async () => {
    if (scanCandidates.length === 0) return;
    const unconfirmed = scanCandidates.filter(
      (c) => c.needs_review && !c.confirmed
    );
    if (unconfirmed.length > 0) {
      showToast("請先勾選確認所有「待確認」的低信心品項", "error");
      return;
    }
    try {
      const payload = scanCandidates.map((c) => ({
        name: c.name,
        category: c.category,
        quantity: Number(c.quantity) || 1,
        unit: c.unit || "份",
        expiry_date: c.predicted_expiry,
        confidence: c.confidence,
        note: c.edge_case ? `HITL 人工確認 (${c.edge_case})` : "影像盤點入庫",
      }));
      const res = await fetch(`${API_BASE}/inventory/batch`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error();
      setScanCandidates([]);
      setScanJob(null);
      setPreviewUrl(null);
      await refreshAll();
      setActiveTab("inventory");
      showToast(`已成功將 ${payload.length} 項食材寫入 SQLite 庫存！`);
    } catch {
      showToast("批次入庫失敗", "error");
    }
  };

  // ================= FR-C & FR-D 食譜管線 =================

  const toggleTool = (tool) => {
    setAllowedTools((prev) =>
      prev.includes(tool) ? prev.filter((t) => t !== tool) : [...prev, tool]
    );
  };

  const handleGenerateRecipe = async () => {
    if (allowedTools.length === 0) {
      showToast("請至少選擇一項烹調工具", "error");
      return;
    }
    if (!geminiApiKey.trim() && !geminiEnvConfigured) {
      showToast("請先設定 Gemini API Key", "error");
      return;
    }
    setIsGenerating(true);
    setPipelineResult(null);
    try {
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
      const data = await res.json();
      if (!res.ok) {
        showToast(typeof data.detail === "string" ? data.detail : "Gemini 食譜生成失敗", "error");
        return;
      }
      setPipelineResult(data);
      await refreshAll(); // 同步待確認食譜；生成時不增加減碳量
      if (data.success) {
        showToast("食譜已生成，料理完成後才能計入減碳量！");
      } else {
        showToast(data.message || "重試達上限，系統已攔截不符合條件的食譜", "error");
      }
    } catch {
      showToast("呼叫食譜 Agent 失敗，請確認後端已啟動", "error");
    } finally {
      setIsGenerating(false);
    }
  };

  const handleCompleteRecipe = async (recipeId) => {
    if (!recipeId || completingRecipeId !== null) return;
    setCompletingRecipeId(recipeId);
    try {
      const res = await fetch(`${API_BASE}/recipes/${recipeId}/complete`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        showToast(typeof data.detail === "string" ? data.detail : "料理完成確認失敗", "error");
        return;
      }

      setPipelineResult((prev) => prev?.recipe_id === recipeId
        ? { ...prev, completion_status: data.completion_status }
        : prev);
      setRecipeHistory((prev) => prev.map((rec) => rec.id === recipeId
        ? { ...rec, completion_status: data.completion_status, completed_at: data.completed_at }
        : rec));
      setStats((prev) => ({ ...prev, carbon_saved_kg: data.carbon_saved_kg,
        progress_percent: data.progress_percent }));
      await refreshAll();
      showToast(data.credited
        ? `料理完成！已計入 ${data.credited_co2_kg} kg CO₂e 減碳量`
        : "這份食譜已確認完成，不會重複計算");
    } catch {
      showToast("確認失敗，請檢查後端連線後再試一次", "error");
    } finally {
      setCompletingRecipeId(null);
    }
  };

  // ================= FR-E 家庭成員與過敏原 =================

  const handleToggleMemberAllergen = async (member, allergen) => {
    const exists = member.allergens.includes(allergen);
    const updatedAllergens = exists
      ? member.allergens.filter((a) => a !== allergen)
      : [...member.allergens, allergen];

    try {
      await fetch(`${API_BASE}/family/members/${member.id}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: member.name,
          role: member.role,
          allergens: updatedAllergens,
          preferences: member.preferences,
        }),
      });
      await refreshAll();
      showToast(`已更新 ${member.name} 的過敏原設定`);
    } catch {
      showToast("更新過敏原失敗", "error");
    }
  };

  const handleAddMember = async (e) => {
    e.preventDefault();
    if (!newMemberName.trim()) return;
    try {
      await fetch(`${API_BASE}/family/members`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newMemberName.trim(),
          role: newMemberRole,
          allergens: newMemberAllergens,
          preferences: newMemberPref,
        }),
      });
      setShowAddMember(false);
      setNewMemberName("");
      setNewMemberAllergens([]);
      setNewMemberPref("");
      await refreshAll();
      showToast("已新增家庭成員");
    } catch {
      showToast("新增成員失敗", "error");
    }
  };

  // 統計即期與過期數量
  const expiringCount = inventory.filter(
    (i) => i.status === "即期" || i.status === "過期"
  ).length;
  const allFamilyAllergens = Array.from(
    new Set(members.flatMap((m) => m.allergens || []))
  );

  const pendingRecipes = recipeHistory.filter((rec) => rec.completion_status === "pending");
  const currentRecipeStatus = recipeHistory.find((rec) => rec.id === pipelineResult?.recipe_id)?.completion_status
    || pipelineResult?.completion_status;
  const recentCreditedRecipes = recipeHistory.filter((rec) => rec.completion_status !== "pending").slice(0, 3);

  return (
    <div className="min-h-screen bg-slate-100 flex justify-center font-sans text-slate-800">
      <div className="w-full max-w-md bg-slate-50 min-h-screen shadow-xl flex flex-col relative pb-20">
        {/* 頂部 Header */}
        <header className="bg-emerald-600 text-white px-4 py-3.5 sticky top-0 z-20 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="bg-white/20 p-1.5 rounded-lg">
                <Leaf className="w-5 h-5" />
              </div>
              <div>
                <h1 className="font-bold text-base leading-tight">
                  智慧冰箱剩食管家
                </h1>
                <p className="text-xs text-emerald-100">
                  {stats.family_name} · 低碳食譜 Agent
                </p>
              </div>
            </div>
            <button
              onClick={refreshAll}
              className="flex items-center gap-1 text-xs bg-white/15 hover:bg-white/25 px-2.5 py-1.5 rounded-full transition"
              title="重新同步後端資料庫"
            >
              {backendOnline ? (
                <>
                  <Wifi className="w-3.5 h-3.5 text-emerald-200" />
                  <span>已連線</span>
                </>
              ) : (
                <>
                  <WifiOff className="w-3.5 h-3.5 text-rose-200" />
                  <span>未連線</span>
                </>
              )}
            </button>
          </div>
        </header>

        {/* 後端離線警告 */}
        {backendOnline === false && (
          <div className="bg-rose-50 border-b border-rose-200 px-4 py-3 text-xs text-rose-700 flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">無法連線至 FastAPI 後端 (localhost:8000)</p>
              <p className="mt-0.5">
                請確認終端機已執行{" "}
                <code className="bg-rose-100 px-1 rounded">
                  python -m uvicorn main:app --reload --port 8000
                </code>
                ，再點右上角重整。
              </p>
            </div>
          </div>
        )}

        {/* Toast 提示 */}
        {toast && (
          <div
            className={`fixed top-16 left-1/2 -translate-x-1/2 z-50 px-4 py-2 rounded-full text-xs font-medium shadow-lg flex items-center gap-1.5 ${
              toast.type === "error"
                ? "bg-rose-600 text-white"
                : "bg-slate-900 text-white"
            }`}
          >
            {toast.type === "error" ? (
              <XCircle className="w-4 h-4" />
            ) : (
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
            )}
            <span>{toast.message}</span>
          </div>
        )}

        {/* ================= 主要內容區 ================= */}
        <main className="flex-1 p-4 space-y-4 overflow-y-auto">
          {/* TAB 1: 冰箱庫存 (FR-B) */}
          {activeTab === "inventory" && (
            <>
              {/* 減碳進度卡片 (NFR-6) */}
              <div className="bg-gradient-to-br from-emerald-600 to-teal-700 text-white rounded-2xl p-4 shadow-sm">
                <div className="flex justify-between items-start">
                  <div>
                    <p className="text-xs text-emerald-100">
                      專案減碳目標追蹤 (1.2 噸 CO₂e)
                    </p>
                    <p className="text-2xl font-bold mt-1">
                      {stats.carbon_saved_kg}{" "}
                      <span className="text-sm font-normal text-emerald-100">
                        kg CO₂e
                      </span>
                    </p>
                  </div>
                  <span className="bg-white/20 text-xs px-2.5 py-1 rounded-full font-medium">
                    庫存 {inventory.length} 項
                  </span>
                </div>
                <div className="mt-3 bg-black/20 rounded-full h-2 overflow-hidden">
                  <div
                    className="bg-emerald-300 h-full rounded-full transition-all"
                    style={{
                      width: `${Math.min(100, Math.max(0, stats.progress_percent))}%`,
                    }}
                  />
                </div>
                <p className="text-[11px] text-emerald-100 mt-1.5">
                  已達成 {stats.progress_percent}% · 確認料理完成後才累計估算減碳量
                </p>
              </div>

              {pendingRecipes.length > 0 && (
                <button onClick={() => setActiveTab("recipe")}
                  className="w-full bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs text-amber-800 flex items-center justify-between">
                  <span className="flex items-center gap-2"><Clock className="w-4 h-4" /> 有 {pendingRecipes.length} 份食譜尚待確認料理完成</span>
                  <span className="font-bold">前往確認</span>
                </button>
              )}

              {/* 即期提醒橫幅 (FR-B3) */}
              {expiringCount > 0 && (
                <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 flex items-center justify-between">
                  <div className="flex items-center gap-2.5">
                    <AlertTriangle className="w-5 h-5 text-amber-600 shrink-0" />
                    <div className="text-xs">
                      <p className="font-semibold text-amber-900">
                        有 {expiringCount} 項食材將於 {alertDays} 天內到期
                      </p>
                      <p className="text-amber-700">
                        建議立即交給 AI 食譜 Agent 優先消耗
                      </p>
                    </div>
                  </div>
                  <button
                    onClick={() => setActiveTab("recipe")}
                    className="text-xs bg-amber-500 hover:bg-amber-600 text-white font-medium px-3 py-1.5 rounded-lg shrink-0"
                  >
                    去煮食
                  </button>
                </div>
              )}

              {/* 操作按鈕列 */}
              <div className="flex items-center justify-between gap-2">
                <h2 className="font-bold text-sm text-slate-700">
                  冰箱庫存清單 (SQLite 同步)
                </h2>
                <div className="flex gap-2">
                  <button
                    onClick={() => setShowAddModal(true)}
                    className="flex items-center gap-1 text-xs bg-emerald-600 hover:bg-emerald-700 text-white px-3 py-1.5 rounded-lg font-medium"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    手動新增
                  </button>
                  <button
                    onClick={() => setShowResetModal(true)}
                    className="flex items-center gap-1 text-xs bg-white border border-rose-200 text-rose-600 hover:bg-rose-50 px-2.5 py-1.5 rounded-lg font-medium"
                  >
                    <RotateCcw className="w-3.5 h-3.5" />
                    重置
                  </button>
                </div>
              </div>

              {/* 庫存列表 */}
              {inventory.length === 0 ? (
                <div className="bg-white rounded-2xl p-8 text-center border border-slate-200">
                  <Refrigerator className="w-10 h-10 text-slate-300 mx-auto mb-2" />
                  <p className="text-sm text-slate-500">目前冰箱空空如也</p>
                  <button
                    onClick={() => setActiveTab("scan")}
                    className="mt-3 text-xs bg-emerald-600 text-white px-4 py-2 rounded-lg"
                  >
                    前往拍照盤點
                  </button>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {inventory.map((item) => {
                    const badgeClass =
                      item.status === "過期"
                        ? "bg-rose-100 text-rose-700 border-rose-200"
                        : item.status === "即期"
                        ? "bg-amber-100 text-amber-800 border-amber-200"
                        : "bg-emerald-50 text-emerald-700 border-emerald-200";
                    return (
                      <div
                        key={item.id}
                        className="bg-white rounded-xl p-3.5 border border-slate-200 shadow-sm"
                      >
                        <div className="flex justify-between items-start">
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="font-bold text-slate-800">
                                {item.name}
                              </span>
                              <span className="text-[11px] bg-slate-100 text-slate-600 px-2 py-0.5 rounded-full">
                                {item.category}
                              </span>
                              <span
                                className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${badgeClass}`}
                              >
                                {item.status}
                              </span>
                            </div>
                            <p className="text-xs text-slate-500 mt-1">
                              到期日：{item.expiry_date}
                              {item.note ? ` · ${item.note}` : ""}
                            </p>
                          </div>
                          <div className="flex items-center gap-1">
                            <button
                              onClick={() => setAnomalyModalItem(item)}
                              className="p-1.5 text-slate-400 hover:text-amber-600 rounded-lg hover:bg-amber-50"
                              title="通報庫存異常 (FR-B4)"
                            >
                              <Flag className="w-4 h-4" />
                            </button>
                            <button
                              onClick={() => handleDeleteItem(item.id, item.name)}
                              className="p-1.5 text-slate-400 hover:text-rose-600 rounded-lg hover:bg-rose-50"
                              title="刪除"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>

                        <div className="mt-2.5 pt-2.5 border-t border-slate-100 flex items-center justify-between">
                          <span className="text-xs text-slate-400">
                            入庫日：{item.added_date}
                          </span>
                          <div className="flex items-center gap-2">
                            <button
                              onClick={() => handleAdjustQuantity(item, -1)}
                              className="w-6 h-6 rounded-full bg-slate-100 hover:bg-slate-200 flex items-center justify-center"
                            >
                              <Minus className="w-3.5 h-3.5" />
                            </button>
                            <span className="text-sm font-semibold min-w-[3.5rem] text-center">
                              {item.quantity} {item.unit}
                            </span>
                            <button
                              onClick={() => handleAdjustQuantity(item, 1)}
                              className="w-6 h-6 rounded-full bg-emerald-100 hover:bg-emerald-200 text-emerald-700 flex items-center justify-center"
                            >
                              <Plus className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </>
          )}

          {/* TAB 2: 拍照盤點 (FR-A) */}
          {activeTab === "scan" && (
            <>
              <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h2 className="font-bold text-sm flex items-center gap-1.5">
                      <Camera className="w-4 h-4 text-emerald-600" />
                      多模態影像盤點 (非同步任務佇列)
                    </h2>
                    <p className="text-xs text-slate-500 mt-0.5">
                      {geminiApiKey.trim()
                        ? "已啟用真實 Gemini Vision API，上傳任意食材照片皆可即時辨識。"
                        : "目前為離線展示模式；點右側鑰匙貼上 Gemini API Key 即可啟用真實 AI 辨識。"}
                    </p>
                  </div>
                  <button
                    onClick={() => setShowApiKeyBox(!showApiKeyBox)}
                    className={`shrink-0 flex items-center gap-1 text-[11px] px-2.5 py-1.5 rounded-lg border font-medium ${
                      geminiApiKey.trim()
                        ? "bg-emerald-50 border-emerald-300 text-emerald-700"
                        : "bg-slate-50 border-slate-200 text-slate-600"
                    }`}
                  >
                    <KeyRound className="w-3.5 h-3.5" />
                    {geminiApiKey.trim() ? "真實 AI 已啟用" : "設定 AI Key"}
                  </button>
                </div>

                {showApiKeyBox && (
                  <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 space-y-2 text-xs">
                    <p className="font-semibold text-slate-700">
                      貼上免費 Gemini API Key（僅存於本機瀏覽器）
                    </p>
                    <div className="flex gap-2">
                      <input
                        type="password"
                        value={geminiApiKey}
                        onChange={(e) => {
                          setGeminiApiKey(e.target.value);
                          localStorage.setItem("gemini_api_key", e.target.value);
                        }}
                        placeholder="AIzaSy..."
                        className="flex-1 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs"
                      />
                      {geminiApiKey && (
                        <button
                          onClick={() => {
                            setGeminiApiKey("");
                            localStorage.removeItem("gemini_api_key");
                            showToast("已清除 API Key");
                          }}
                          className="px-2.5 py-1.5 rounded-lg bg-rose-50 text-rose-600 border border-rose-200"
                        >
                          清除
                        </button>
                      )}
                    </div>
                    <p className="text-[11px] text-slate-500">
                      申請後貼上即可直接拍真實冰箱、食材或上傳範例照片進行真實多模態辨識。
                    </p>
                  </div>
                )}

                <input
                  ref={fileInputRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  onChange={handleFileChange}
                  className="hidden"
                />

                <div className="grid grid-cols-2 gap-2.5">
                  <button
                    onClick={() => fileInputRef.current?.click()}
                    disabled={isScanning}
                    className="flex items-center justify-center gap-1.5 bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white text-xs font-semibold py-3 rounded-xl"
                  >
                    <Upload className="w-4 h-4" />
                    拍照／選擇照片
                  </button>
                  <button
                    onClick={handleLoadDemoPhoto}
                    disabled={isScanning}
                    className="flex items-center justify-center gap-1.5 bg-slate-800 hover:bg-slate-900 disabled:opacity-50 text-white text-xs font-semibold py-3 rounded-xl"
                  >
                    <Sparkles className="w-4 h-4 text-amber-300" />
                    載入範例冰箱照
                  </button>
                </div>

                {previewUrl && (
                  <div className="relative rounded-xl overflow-hidden border border-slate-200">
                    <img
                      src={previewUrl}
                      alt="冰箱預覽"
                      className="w-full h-44 object-cover"
                    />
                    {scanJob && (
                      <div className="bg-slate-900/80 text-white text-[11px] px-3 py-1.5 flex justify-between items-center">
                        <span>
                          Job ID: {scanJob.job_id} ({scanJob.status})
                        </span>
                        {scanJob.elapsed_ms > 0 && (
                          <span className="text-emerald-300">
                            耗時 {(scanJob.elapsed_ms / 1000).toFixed(2)}s (NFR-3 ≤10s ✓)
                          </span>
                        )}
                      </div>
                    )}
                  </div>
                )}

                {isScanning && (
                  <div className="flex items-center justify-center gap-2 py-4 text-xs text-emerald-700 bg-emerald-50 rounded-xl">
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    <span>非同步背景辨識中，前端持續輪詢任務狀態...</span>
                  </div>
                )}
              </div>

              {/* HITL 人工確認面板 (FR-A3, FR-A4) */}
              {scanCandidates.length > 0 && (
                <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="font-bold text-sm text-slate-800">
                      HITL 辨識結果確認 ({scanCandidates.length} 項)
                    </h3>
                    <span className="text-[11px] text-slate-500">
                      確認後才寫入 SQLite
                    </span>
                  </div>

                  <div className="space-y-2.5">
                    {scanCandidates.map((item, idx) => (
                      <div
                        key={item._key}
                        className={`rounded-xl p-3 border ${
                          item.needs_review && !item.confirmed
                            ? "bg-amber-50/70 border-amber-300"
                            : "bg-slate-50 border-slate-200"
                        }`}
                      >
                        <div className="flex justify-between items-center gap-2">
                          <input
                            type="text"
                            value={item.name}
                            onChange={(e) =>
                              updateCandidate(idx, "name", e.target.value)
                            }
                            className="font-bold text-sm bg-white border border-slate-200 rounded-lg px-2 py-1 w-32"
                          />
                          <div className="flex items-center gap-1.5">
                            <span
                              className={`text-[11px] px-2 py-0.5 rounded-full font-medium ${
                                item.confidence < 0.8
                                  ? "bg-amber-200 text-amber-900"
                                  : "bg-emerald-100 text-emerald-800"
                              }`}
                            >
                              信心 {(item.confidence * 100).toFixed(0)}%
                            </span>
                            <button
                              onClick={() => removeCandidate(idx)}
                              className="text-slate-400 hover:text-rose-600 p-1"
                            >
                              <Trash2 className="w-4 h-4" />
                            </button>
                          </div>
                        </div>

                        {item.edge_case && (
                          <p className="text-[11px] text-amber-800 mt-1.5 flex items-center gap-1">
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
                            {item.edge_case}
                          </p>
                        )}

                        <div className="grid grid-cols-3 gap-2 mt-2 text-xs">
                          <input
                            type="number"
                            step="0.5"
                            value={item.quantity}
                            onChange={(e) =>
                              updateCandidate(idx, "quantity", e.target.value)
                            }
                            className="bg-white border border-slate-200 rounded-lg px-2 py-1"
                            placeholder="數量"
                          />
                          <input
                            type="text"
                            value={item.unit}
                            onChange={(e) =>
                              updateCandidate(idx, "unit", e.target.value)
                            }
                            className="bg-white border border-slate-200 rounded-lg px-2 py-1"
                            placeholder="單位"
                          />
                          <input
                            type="date"
                            value={item.predicted_expiry}
                            onChange={(e) =>
                              updateCandidate(
                                idx,
                                "predicted_expiry",
                                e.target.value
                              )
                            }
                            className="bg-white border border-slate-200 rounded-lg px-1.5 py-1 text-[11px]"
                          />
                        </div>

                        {item.needs_review && (
                          <label className="mt-2 flex items-center gap-2 text-xs font-medium text-amber-900 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={item.confirmed}
                              onChange={(e) =>
                                updateCandidate(
                                  idx,
                                  "confirmed",
                                  e.target.checked
                                )
                              }
                              className="rounded text-emerald-600"
                            />
                            我已人工確認此低信心品項與數量正確
                          </label>
                        )}
                      </div>
                    ))}
                  </div>

                  <button
                    onClick={handleCommitCandidates}
                    className="w-full bg-emerald-600 hover:bg-emerald-700 text-white font-semibold text-sm py-2.5 rounded-xl shadow-sm"
                  >
                    確認無誤，批次寫入冰箱庫存
                  </button>
                </div>
              )}
            </>
          )}

          {/* TAB 3: 低碳食譜 Agent (FR-C & FR-D) */}
          {activeTab === "recipe" && (
            <>
              <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-3.5">
                <div className="flex items-center justify-between">
                  <h2 className="font-bold text-sm flex items-center gap-1.5">
                    <ChefHat className="w-4 h-4 text-emerald-600" />
                    低碳食譜 Agent (Pipes & Filters)
                  </h2>
                  <span className="text-[11px] bg-rose-50 text-rose-700 border border-rose-200 px-2 py-0.5 rounded-full">
                    防護中：{allFamilyAllergens.join("、") || "無"}
                  </span>
                </div>

                <div className="bg-slate-50 border border-slate-200 rounded-xl p-3 text-xs space-y-2">
                  <label className="font-semibold text-slate-700 flex items-center gap-1.5">
                    <KeyRound className="w-4 h-4 text-emerald-600" /> Gemini API Key（與拍照盤點共用）
                  </label>
                  <div className="flex gap-2">
                    <input aria-label="Gemini API Key" type="password" autoComplete="off"
                      value={geminiApiKey} placeholder={geminiEnvConfigured ? "已設定後端金鑰，可留空" : "請輸入 Gemini API Key"}
                      onChange={e => {
                        setGeminiApiKey(e.target.value);
                        localStorage.setItem("gemini_api_key", e.target.value);
                      }}
                      className="flex-1 min-w-0 bg-white border border-slate-200 rounded-lg px-2.5 py-1.5" />
                    {geminiApiKey && <button type="button" onClick={() => {
                      setGeminiApiKey("");
                      localStorage.removeItem("gemini_api_key");
                    }} className="px-2.5 rounded-lg text-rose-600 border border-rose-200 bg-rose-50">清除</button>}
                  </div>
                  <p className="text-[11px] text-slate-500">
                    {geminiApiKey.trim() || geminiEnvConfigured
                      ? "使用真正 Gemini AI 生成，仍須通過本地過敏原檢查。"
                      : "請設定 API Key，才能生成食譜。沒有金鑰時不使用固定模板。"}
                  </p>
                </div>

                {/* 備菜時間 (FR-C2) */}
                <div>
                  <div className="flex justify-between text-xs mb-1">
                    <span className="font-medium text-slate-600 flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5" /> 備菜時間上限
                    </span>
                    <span className="font-bold text-emerald-700">
                      {maxPrepTime} 分鐘內
                    </span>
                  </div>
                  <div className="grid grid-cols-4 gap-1.5">
                    {[10, 15, 20, 30].map((min) => (
                      <button
                        key={min}
                        onClick={() => setMaxPrepTime(min)}
                        className={`py-1.5 rounded-lg text-xs font-medium border ${
                          maxPrepTime === min
                            ? "bg-emerald-600 text-white border-emerald-600"
                            : "bg-slate-50 text-slate-600 border-slate-200"
                        }`}
                      >
                        {min} 分
                      </button>
                    ))}
                  </div>
                </div>

                {/* 烹調工具 (FR-C2) */}
                <div>
                  <p className="text-xs font-medium text-slate-600 mb-1.5">
                    可用烹調工具
                  </p>
                  <div className="flex flex-wrap gap-2">
                    {TOOL_OPTIONS.map((tool) => {
                      const selected = allowedTools.includes(tool);
                      return (
                        <button
                          key={tool}
                          onClick={() => toggleTool(tool)}
                          className={`px-3 py-1.5 rounded-full text-xs font-medium border transition ${
                            selected
                              ? "bg-emerald-50 border-emerald-500 text-emerald-800"
                              : "bg-white border-slate-200 text-slate-500"
                          }`}
                        >
                          {selected ? "✓ " : "+ "}
                          {tool}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Demo 展示開關 */}
                <label className="flex items-start gap-2 bg-amber-50 border border-amber-200 rounded-xl p-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={simulateHallucination}
                    onChange={(e) => setSimulateHallucination(e.target.checked)}
                    className="mt-0.5 rounded text-amber-600"
                  />
                  <div className="text-xs">
                    <p className="font-semibold text-amber-900">
                      🧪 展示模式：模擬 AI 初稿含過敏原
                    </p>
                    <p className="text-[11px] text-amber-700">
                      第 1 次 Gemini 生成的初稿會刻意加入已知家庭過敏原（如有），展示本地 Filter 2 攔截與重試。
                    </p>
                  </div>
                </label>

                <button
                  onClick={handleGenerateRecipe}
                  disabled={isGenerating}
                  className="w-full bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-semibold text-sm py-3 rounded-xl flex items-center justify-center gap-2 shadow-sm"
                >
                  {isGenerating ? (
                    <>
                      <RefreshCw className="w-4 h-4 animate-spin" />
                      管線執行中...
                    </>
                  ) : (
                    <>
                      <Sparkles className="w-4 h-4" />
                      使用 Gemini AI 生成低碳食譜
                    </>
                  )}
                </button>
              </div>

              {/* 管線監控稽核日誌 */}
              {pipelineResult && (
                <div className="bg-slate-900 text-slate-100 rounded-2xl p-4 space-y-2.5 shadow-sm">
                  <h3 className="text-xs font-bold text-emerald-400 uppercase tracking-wider flex items-center gap-1.5">
                    <ShieldCheck className="w-4 h-4" />
                    Pipes & Filters 後端即時稽核日誌
                  </h3>
                  <div className="space-y-2">
                    {(pipelineResult.audit_log || []).map((log, idx) => (
                      <div
                        key={idx}
                        className={`text-xs p-2.5 rounded-lg border ${
                          log.status === "rejected"
                            ? "bg-rose-950/70 border-rose-500/50 text-rose-200"
                            : log.status === "passed" ||
                              log.status === "completed"
                            ? "bg-emerald-950/60 border-emerald-500/40 text-emerald-200"
                            : "bg-slate-800 border-slate-700 text-slate-200"
                        }`}
                      >
                        <div className="flex justify-between font-semibold mb-0.5">
                          <span>
                            [第 {log.attempt} 次] {log.stage}
                          </span>
                          <span className="uppercase text-[10px]">
                            {log.status}
                          </span>
                        </div>
                        <p className="text-[11px] opacity-90">{log.detail}</p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* 最終安全食譜結果 */}
              {pipelineResult?.success && pipelineResult.recipe && (
                <div className="bg-white rounded-2xl p-4 border border-emerald-200 shadow-sm space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <span className="inline-flex items-center gap-1 text-[11px] bg-emerald-100 text-emerald-800 font-semibold px-2 py-0.5 rounded-full">
                        <ShieldCheck className="w-3.5 h-3.5" />
                        過敏原 100% 檢核通過
                      </span>
                      <h3 className="text-lg font-bold text-slate-800 mt-1">
                        {pipelineResult.recipe.title}
                      </h3>
                    </div>
                  </div>

                  {/* 碳足跡指標 (FR-C4) */}
                  <div className="grid grid-cols-3 gap-2 bg-emerald-50 rounded-xl p-2.5 text-center">
                    <div>
                      <p className="text-[10px] text-slate-500">本食譜碳排</p>
                      <p className="text-sm font-bold text-slate-800">
                        {pipelineResult.carbon.recipe_carbon_kg} kg
                      </p>
                    </div>
                    <div>
                      <p className="text-[10px] text-slate-500">外食基準</p>
                      <p className="text-sm font-bold text-slate-500 line-through">
                        {pipelineResult.carbon.takeout_baseline_kg} kg
                      </p>
                    </div>
                    <div>
                      <p className="text-[10px] text-emerald-700 font-medium">
                        {currentRecipeStatus === "completed" ? "已計入減碳" : "預估減碳"}
                      </p>
                      <p className="text-sm font-bold text-emerald-700">
                        -{pipelineResult.carbon.saved_co2_kg} kg
                      </p>
                    </div>
                  </div>

                  <div>
                    <p className="text-xs font-bold text-slate-700 mb-1">
                      使用食材 ({pipelineResult.recipe.prep_time_min} 分鐘 ·{" "}
                      {pipelineResult.recipe.tools.join(" / ")})
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {pipelineResult.recipe.ingredients.map((ing, i) => (
                        <span
                          key={i}
                          className="text-xs bg-slate-100 text-slate-700 px-2.5 py-1 rounded-full"
                        >
                          {ing}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div>
                    <p className="text-xs font-bold text-slate-700 mb-1">
                      料理步驟
                    </p>
                    <ol className="list-decimal list-inside space-y-1.5 text-xs text-slate-600">
                      {pipelineResult.recipe.steps.map((step, i) => (
                        <li key={i}>{step}</li>
                      ))}
                    </ol>
                  </div>

                  {/* 料理完成確認：僅使用者確認後才把預估減碳量計入專案 */}
                  {currentRecipeStatus === "pending" && (
                    <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 space-y-2">
                      <p className="text-sm font-bold text-amber-900">
                        {deferredRecipeId === pipelineResult.recipe_id ? "尚未完成料理" : "你已經完成這份料理了嗎？"}
                      </p>
                      <p className="text-xs text-amber-800">
                        完成後才會將預估 {pipelineResult.carbon.saved_co2_kg} kg CO₂e 加入專案減碳目標追蹤。尚未料理不會增加數字。
                      </p>
                      <div className="grid grid-cols-2 gap-2">
                        <button onClick={() => handleCompleteRecipe(pipelineResult.recipe_id)}
                          disabled={completingRecipeId !== null}
                          className="rounded-lg bg-emerald-600 text-white font-semibold text-xs py-2.5 disabled:opacity-50">
                          {completingRecipeId === pipelineResult.recipe_id ? "確認中..." : "是，已完成料理"}
                        </button>
                        <button onClick={() => {
                          setDeferredRecipeId(pipelineResult.recipe_id);
                          showToast("已保留待確認食譜，完成料理後再回來確認");
                        }} disabled={completingRecipeId !== null}
                          className="rounded-lg bg-white border border-amber-300 text-amber-800 font-medium text-xs py-2.5 disabled:opacity-50">
                          尚未完成，稍後確認
                        </button>
                      </div>
                    </div>
                  )}
                  {currentRecipeStatus === "completed" && (
                    <div className="bg-emerald-50 border border-emerald-200 text-emerald-800 rounded-xl p-3 text-xs font-semibold flex items-center gap-2">
                      <CheckCircle2 className="w-4 h-4" /> 已確認料理完成・減碳量已計入
                    </div>
                  )}

                  <button onClick={() => setActiveTab("shopping")}
                    className="w-full flex items-center justify-center gap-2 py-2 rounded-lg bg-emerald-50 text-emerald-700 text-xs font-semibold">
                    <ShoppingCart className="w-4 h-4" />查看食譜缺料與購物清單
                  </button>

                  {/* FR-D5 安全提醒 */}
                  <div className="bg-amber-50 border border-amber-200 rounded-xl p-2.5 text-[11px] text-amber-900 flex items-center gap-1.5">
                    <ShieldAlert className="w-4 h-4 shrink-0 text-amber-600" />
                    <span>{pipelineResult.disclaimer}</span>
                  </div>
                </div>
              )}

              {/* 保留所有尚未完成的食譜，重新整理頁面後仍可確認 */}
              {pendingRecipes.some((rec) => rec.id !== pipelineResult?.recipe_id) && (
                <div className="bg-white rounded-2xl p-4 border border-amber-200 space-y-3">
                  <h3 className="font-bold text-sm text-amber-800">待確認料理紀錄</h3>
                  {pendingRecipes.filter((rec) => rec.id !== pipelineResult?.recipe_id).map((rec) => (
                    <div key={rec.id} className="border-b last:border-0 border-slate-100 pb-3 last:pb-0 space-y-2">
                      <p className="text-sm font-semibold text-slate-800">{rec.title}</p>
                      <p className="text-[11px] text-slate-500">{rec.created_at.replace("T", " ")} · 預估減碳 {rec.saved_co2_kg} kg（尚未計入）</p>
                      <details className="text-xs text-slate-600">
                        <summary className="cursor-pointer font-medium">查看食譜與料理步驟</summary>
                        <p className="mt-2">食材：{rec.ingredients.join("、")}</p>
                        <ol className="list-decimal list-inside mt-1 space-y-1">
                          {rec.steps.map((step, i) => <li key={i}>{step}</li>)}
                        </ol>
                      </details>
                      <button onClick={() => handleCompleteRecipe(rec.id)}
                        disabled={completingRecipeId !== null}
                        className="w-full bg-emerald-600 rounded-lg text-white text-xs font-semibold py-2 disabled:opacity-50">
                        {completingRecipeId === rec.id ? "確認中..." : "確認料理完成"}
                      </button>
                    </div>
                  ))}
                </div>
              )}

              {/* 歷史食譜紀錄 */}
              {recentCreditedRecipes.length > 0 && (
                <div className="bg-white rounded-2xl p-4 border border-slate-200 space-y-2">
                  <h3 className="font-bold text-xs text-slate-600">
                    最近已計入減碳的紀錄
                  </h3>
                  {recentCreditedRecipes.map((rec) => (
                    <div key={rec.id}
                      className="flex justify-between items-center gap-2 text-xs py-1.5 border-b last:border-0 border-slate-100">
                      <div>
                        <p className="font-medium text-slate-700">{rec.title}</p>
                        <p className="text-[10px] text-slate-500">
                          {rec.completion_status === "legacy" ? "舊版已計入（未經料理確認）" : "已確認完成"}
                        </p>
                      </div>
                      <span className="text-emerald-700 font-semibold shrink-0">
                        減碳 {rec.saved_co2_kg} kg
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}

          {activeTab === "shopping" && (
            <ShoppingList apiBase={API_BASE} inventory={inventory} categories={CATEGORIES}
              recipe={pipelineResult?.success ? pipelineResult.recipe : null}
              refreshAll={refreshAll} showToast={showToast} />
          )}

          {/* TAB 4: 家庭與設定 (FR-E & NFR-7) */}
          {activeTab === "family" && (
            <>
              {/* 家庭成員與過敏原維護 (FR-D1, FR-E) */}
              <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-3">
                <div className="flex justify-between items-center">
                  <h2 className="font-bold text-sm flex items-center gap-1.5">
                    <Users className="w-4 h-4 text-emerald-600" />
                    家庭成員與過敏原防護清單
                  </h2>
                  <button
                    onClick={() => setShowAddMember(!showAddMember)}
                    className="text-xs bg-emerald-50 text-emerald-700 font-medium px-2.5 py-1 rounded-lg"
                  >
                    + 新增成員
                  </button>
                </div>

                {showAddMember && (
                  <form
                    onSubmit={handleAddMember}
                    className="bg-slate-50 p-3 rounded-xl border border-slate-200 space-y-2 text-xs"
                  >
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        type="text"
                        required
                        placeholder="成員姓名"
                        value={newMemberName}
                        onChange={(e) => setNewMemberName(e.target.value)}
                        className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5"
                      />
                      <input
                        type="text"
                        placeholder="飲食偏好 (選填)"
                        value={newMemberPref}
                        onChange={(e) => setNewMemberPref(e.target.value)}
                        className="bg-white border border-slate-200 rounded-lg px-2.5 py-1.5"
                      />
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {ALLERGEN_OPTIONS.map((a) => {
                        const active = newMemberAllergens.includes(a);
                        return (
                          <button
                            type="button"
                            key={a}
                            onClick={() =>
                              setNewMemberAllergens((prev) =>
                                active
                                  ? prev.filter((x) => x !== a)
                                  : [...prev, a]
                              )
                            }
                            className={`px-2 py-0.5 rounded-full border ${
                              active
                                ? "bg-rose-600 text-white border-rose-600"
                                : "bg-white text-slate-600 border-slate-200"
                            }`}
                          >
                            {a}
                          </button>
                        );
                      })}
                    </div>
                    <button
                      type="submit"
                      className="w-full bg-emerald-600 text-white font-semibold py-1.5 rounded-lg"
                    >
                      儲存成員至資料庫
                    </button>
                  </form>
                )}

                <div className="space-y-3">
                  {members.map((m) => (
                    <div
                      key={m.id}
                      className="border border-slate-200 rounded-xl p-3 bg-slate-50/50"
                    >
                      <div className="flex justify-between items-center mb-2">
                        <div>
                          <span className="font-bold text-sm text-slate-800">
                            {m.name}
                          </span>
                          <span className="ml-2 text-[11px] bg-slate-200 text-slate-700 px-2 py-0.5 rounded-full">
                            {m.role}
                          </span>
                        </div>
                        {m.preferences && (
                          <span className="text-[11px] text-slate-500">
                            偏好：{m.preferences}
                          </span>
                        )}
                      </div>
                      <p className="text-[11px] text-slate-500 mb-1.5">
                        點擊切換此成員過敏原（即時同步 SQLite）：
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {ALLERGEN_OPTIONS.map((a) => {
                          const has = (m.allergens || []).includes(a);
                          return (
                            <button
                              key={a}
                              onClick={() => handleToggleMemberAllergen(m, a)}
                              className={`text-[11px] px-2.5 py-0.5 rounded-full border transition ${
                                has
                                  ? "bg-rose-600 text-white border-rose-600 font-medium"
                                  : "bg-white text-slate-500 border-slate-200 hover:border-slate-300"
                              }`}
                            >
                              {has ? "⚠ " : ""}
                              {a}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* 庫存異常通報紀錄 (FR-B4) */}
              <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-2.5">
                <h3 className="font-bold text-sm flex items-center gap-1.5">
                  <Flag className="w-4 h-4 text-amber-600" />
                  家庭庫存異常通報日誌 ({anomalies.length})
                </h3>
                {anomalies.length === 0 ? (
                  <p className="text-xs text-slate-400">目前尚無異常通報紀錄</p>
                ) : (
                  anomalies.map((a) => (
                    <div
                      key={a.id}
                      className="text-xs bg-amber-50/70 border border-amber-200 rounded-xl p-2.5"
                    >
                      <div className="flex justify-between font-semibold text-amber-900">
                        <span>
                          {a.item_name} · {a.reporter}
                        </span>
                        <span className="text-[10px] font-normal text-amber-700">
                          {a.created_at}
                        </span>
                      </div>
                      <p className="text-amber-800 mt-0.5">{a.description}</p>
                    </div>
                  ))
                )}
              </div>

              {/* NFR-7 專業標準與資料出處 */}
              {references && (
                <div className="bg-white rounded-2xl p-4 border border-slate-200 shadow-sm space-y-2.5">
                  <h3 className="font-bold text-sm flex items-center gap-1.5">
                    <BookOpen className="w-4 h-4 text-emerald-600" />
                    專業標準與公開資料出處 (NFR-7)
                  </h3>
                  {references.sources.map((src, i) => (
                    <div
                      key={i}
                      className="bg-slate-50 rounded-xl p-2.5 border border-slate-200 text-xs"
                    >
                      <p className="font-bold text-slate-800">{src.category}</p>
                      <p className="text-emerald-700 font-medium mt-0.5">
                        出處：{src.source}
                      </p>
                      <p className="text-slate-500 mt-0.5 text-[11px]">
                        {src.description}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </>
          )}
        </main>

        {/* ================= 底部導覽列 ================= */}
        <nav className="fixed bottom-0 w-full max-w-md bg-white border-t border-slate-200 grid grid-cols-5 py-2 px-1 z-30">
          {[
            { id: "inventory", label: "庫存", icon: Refrigerator },
            { id: "scan", label: "拍照盤點", icon: Camera },
            { id: "recipe", label: "低碳食譜", icon: ChefHat },
            { id: "shopping", label: "購物清單", icon: ShoppingCart },
            { id: "family", label: "家庭設定", icon: Users },
          ].map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`flex flex-col items-center gap-0.5 py-1 rounded-xl transition ${
                  active
                    ? "text-emerald-600 font-bold"
                    : "text-slate-400 hover:text-slate-600"
                }`}
              >
                <Icon className="w-5 h-5" />
                <span className="text-[11px]">{tab.label}</span>
              </button>
            );
          })}
        </nav>

        {/* ================= Modals ================= */}

        {/* 新增食材 Modal */}
        {showAddModal && (
          <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
            <form
              onSubmit={handleAddItem}
              className="bg-white rounded-2xl p-5 w-full max-w-sm space-y-3 shadow-xl"
            >
              <h3 className="font-bold text-base">手動新增食材</h3>
              <input
                type="text"
                required
                placeholder="食材名稱（例如：高麗菜）"
                value={newItem.name}
                onChange={(e) =>
                  setNewItem({ ...newItem, name: e.target.value })
                }
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
              />
              <div className="grid grid-cols-2 gap-2">
                <select
                  value={newItem.category}
                  onChange={(e) =>
                    setNewItem({ ...newItem, category: e.target.value })
                  }
                  className="border border-slate-200 rounded-xl px-3 py-2 text-sm"
                >
                  {CATEGORIES.map((c) => (
                    <option key={c} value={c}>
                      {c}
                    </option>
                  ))}
                </select>
                <div className="flex gap-1.5">
                  <input
                    type="number"
                    step="0.5"
                    min="0.5"
                    value={newItem.quantity}
                    onChange={(e) =>
                      setNewItem({ ...newItem, quantity: e.target.value })
                    }
                    className="w-16 border border-slate-200 rounded-xl px-2 py-2 text-sm"
                  />
                  <input
                    type="text"
                    value={newItem.unit}
                    onChange={(e) =>
                      setNewItem({ ...newItem, unit: e.target.value })
                    }
                    className="flex-1 min-w-0 border border-slate-200 rounded-xl px-2 py-2 text-sm"
                    placeholder="單位"
                  />
                </div>
              </div>
              <div>
                <label className="text-xs text-slate-500">
                  到期日（留空則由後端依保存參考表自動預測）
                </label>
                <input
                  type="date"
                  value={newItem.expiry_date}
                  onChange={(e) =>
                    setNewItem({ ...newItem, expiry_date: e.target.value })
                  }
                  className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm mt-1"
                />
              </div>
              <div className="flex gap-2 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAddModal(false)}
                  className="flex-1 py-2 rounded-xl border border-slate-200 text-sm"
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="flex-1 py-2 rounded-xl bg-emerald-600 text-white font-semibold text-sm"
                >
                  新增入庫
                </button>
              </div>
            </form>
          </div>
        )}

        {/* 二次確認重置庫存 Modal (FR-B5) */}
        {showResetModal && (
          <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
            <div className="bg-white rounded-2xl p-5 w-full max-w-sm space-y-3 shadow-xl">
              <div className="flex items-center gap-2 text-rose-600 font-bold">
                <AlertTriangle className="w-5 h-5" />
                <h3>確認一鍵清空庫存？</h3>
              </div>
              <p className="text-xs text-slate-600">
                此操作將清空 SQLite 資料庫中目前所有冰箱食材紀錄（FR-B5 二次確認防護）。
              </p>
              <div className="flex gap-2 pt-2">
                <button
                  onClick={() => setShowResetModal(false)}
                  className="flex-1 py-2 rounded-xl border border-slate-200 text-sm"
                >
                  取消
                </button>
                <button
                  onClick={handleResetInventory}
                  className="flex-1 py-2 rounded-xl bg-rose-600 text-white font-semibold text-sm"
                >
                  確定清空
                </button>
              </div>
            </div>
          </div>
        )}

        {/* 異常通報 Modal (FR-B4) */}
        {anomalyModalItem && (
          <div className="fixed inset-0 bg-black/40 z-50 flex items-center justify-center p-4">
            <form
              onSubmit={handleSubmitAnomaly}
              className="bg-white rounded-2xl p-5 w-full max-w-sm space-y-3 shadow-xl"
            >
              <h3 className="font-bold text-base">
                通報「{anomalyModalItem.name}」庫存異常
              </h3>
              <select
                value={anomalyReporter}
                onChange={(e) => setAnomalyReporter(e.target.value)}
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
              >
                {members.map((m) => (
                  <option key={m.id} value={m.name}>
                    通報人：{m.name}
                  </option>
                ))}
              </select>
              <textarea
                rows={3}
                required
                value={anomalyDesc}
                onChange={(e) => setAnomalyDesc(e.target.value)}
                className="w-full border border-slate-200 rounded-xl px-3 py-2 text-sm"
                placeholder="請說明異常狀況（例如：被吃掉了但沒扣庫存）"
              />
              <div className="flex gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setAnomalyModalItem(null)}
                  className="flex-1 py-2 rounded-xl border border-slate-200 text-sm"
                >
                  取消
                </button>
                <button
                  type="submit"
                  className="flex-1 py-2 rounded-xl bg-amber-500 text-white font-semibold text-sm"
                >
                  送出通報
                </button>
              </div>
            </form>
          </div>
        )}
      </div>
    </div>
  );
}
