import { useCallback, useEffect, useRef, useState } from "react";
import { ShoppingCart, Plus, Trash2, CheckCircle2, RefreshCw } from "lucide-react";

const blank = { name: "", category: "其他", unit: "份", quantity: "1" };
const inputStyle = "w-full min-w-0 border border-slate-200 bg-white rounded-lg px-2 py-2 text-xs";
const actionStyle = "rounded-lg px-3 py-2 bg-emerald-600 text-white font-medium text-xs disabled:opacity-50";
const sourceLabels = { manual: "手動新增", low_stock: "庫存不足", recipe: "食譜缺料" };

export default function ShoppingList({ apiBase, inventory, categories, recipe, refreshAll, showToast }) {
  const [data, setData] = useState({ items: [], rules: [], history: [] });
  const [form, setForm] = useState(blank);
  const [ruleForm, setRuleForm] = useState(blank);
  const [editing, setEditing] = useState(false);
  const itemFormRef = useRef(null);
  const [purchase, setPurchase] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const request = useCallback(async (path = "", method = "GET", body) => {
    const res = await fetch(apiBase + "/shopping" + path, {
      method,
      ...(body === undefined ? {} : {
        headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      }),
    });
    const result = await res.json();
    if (!res.ok) {
      throw new Error(typeof result.detail === "string" ? result.detail : "購物清單資料格式錯誤或服務暫時無法使用");
    }
    return result;
  }, [apiBase]);

  const reload = useCallback(async () => {
    try {
      setData(await request());
      setError("");
    } catch (err) {
      setError(err.message || "無法載入購物清單");
    }
  }, [request]);

  useEffect(() => {
    let active = true;
    request().then(result => {
      if (active) { setData(result); setError(""); }
    }).catch(err => {
      if (active) setError(err.message || "無法載入購物清單");
    });
    return () => { active = false; };
  }, [request]);

  const mutate = async (path, method, body, message, after) => {
    setBusy(true);
    try {
      const result = await request(path, method, body);
      if (after) after();
      await reload();
      await refreshAll();
      showToast(typeof message === "function" ? message(result) : message);
    } catch (err) {
      showToast(err.message || "操作失敗", "error");
    } finally {
      setBusy(false);
    }
  };

  const save = (e, isRule) => {
    e.preventDefault();
    const value = isRule ? ruleForm : form;
    const { quantity, ...other } = value;
    const body = { ...other, [isRule ? "minimum" : "quantity"]: Number(quantity) };
    mutate(isRule ? "/rules" : "/items", isRule ? "PUT" : "POST", body,
      isRule ? "已儲存最低庫存規則" : "已儲存購物項目",
      () => { if (isRule) setRuleForm(blank); else { setForm(blank); setEditing(false); } });
  };

  const fields = (value, setter, qtyLabel, lockKey = false) => (
    <div className="grid grid-cols-2 gap-2">
      <label className="col-span-2 text-[11px] text-slate-600">食材名稱
        <input required disabled={lockKey} value={value.name} maxLength={100} onChange={e => setter({ ...value, name: e.target.value })}
          className={inputStyle} placeholder="例如：雞蛋" />
      </label>
      <label className="text-[11px] text-slate-600">分類
        <select value={value.category} onChange={e => setter({ ...value, category: e.target.value })} className={inputStyle}>
          {categories.map(c => <option key={c}>{c}</option>)}
        </select>
      </label>
      <label className="text-[11px] text-slate-600">單位
        <input required disabled={lockKey} value={value.unit} maxLength={30} onChange={e => setter({ ...value, unit: e.target.value })} className={inputStyle}/>
      </label>
      <label className="col-span-2 text-[11px] text-slate-600">{qtyLabel}
        <input required type="number" min="0.001" max="100000" step="any" value={value.quantity}
          onChange={e => setter({ ...value, quantity: e.target.value })} className={inputStyle}/>
      </label>
    </div>
  );

  const suggestionCount = data.rules.filter(r => r.suggested > 0).length;
  return (
    <div className="space-y-4">
      <div className="bg-emerald-600 text-white rounded-2xl p-4 shadow-sm">
        <h2 className="font-bold flex items-center gap-2"><ShoppingCart className="w-5 h-5"/>智慧購物清單</h2>
        <div className="grid grid-cols-2 gap-2 mt-3 text-center">
          <div className="bg-white/15 rounded-xl p-2"><p className="text-2xl font-bold">{data.items.length}</p><p className="text-xs">待購買品項</p></div>
          <div className="bg-white/15 rounded-xl p-2"><p className="text-2xl font-bold">{suggestionCount}</p><p className="text-xs">待補貨品項</p></div>
        </div>
      </div>
      {error && <div role="alert" className="bg-rose-50 text-rose-700 rounded-xl p-3 text-xs">{error} <button onClick={reload} className="underline">重試</button></div>}
      <section className="bg-white rounded-2xl p-4 border border-slate-200 space-y-3">
        <h3 className="font-bold text-sm">智慧補貨建議</h3>
        <p className="text-xs text-slate-500">以最低庫存 − 未過期庫存 − 待購數量計算缺口，同品名、同單位才合計。</p>
        {data.rules.length === 0 && <p className="text-xs text-slate-400">請先建立最低庫存規則。</p>}
        {data.rules.map(r => (
          <div key={r.id} className="bg-slate-50 border border-slate-200 rounded-xl p-3 text-xs">
            <div className="flex justify-between items-center">
              <span className="font-bold">{r.name} · 目標 {r.minimum} {r.unit}</span>
              <button aria-label={"刪除規則 " + r.name} disabled={busy} onClick={() => mutate("/rules/" + r.id,"DELETE",undefined,"已刪除規則")} className="text-rose-500"><Trash2 className="w-4 h-4"/></button>
            </div>
            <p className="text-slate-500 mt-1">現有 {r.available} · 待購 {r.planned} {r.unit}</p>
            <p className={r.suggested > 0 ? "text-amber-700 font-semibold mt-1" : "text-emerald-700 mt-1"}>
              {r.suggested > 0 ? "建議補貨 " + r.suggested + " " + r.unit : "庫存或待購數量足夠"}
            </p>
          </div>
        ))}
        <button className={actionStyle + " w-full flex items-center justify-center gap-1"} disabled={busy || suggestionCount === 0}
          onClick={() => mutate("/suggest/low-stock","POST",undefined,r => "已加入 " + r.added_count + " 項補貨建議")}>
          <RefreshCw className="w-4 h-4"/> 一鍵加入不足品項
        </button>
        <form onSubmit={e => save(e,true)} className="space-y-2 border-t border-slate-100 pt-3">
          <h4 className="font-bold text-xs">設定／更新最低庫存</h4>
          <select aria-label="從現有庫存選擇" className={inputStyle} value="" onChange={e => {
            const item = inventory.find(i => String(i.id) === e.target.value);
            if (item) setRuleForm({ name:item.name, category:item.category, unit:item.unit, quantity:"1" });
          }}>
            <option value="">從現有庫存選取食材（選填）</option>
            {inventory.map(i => <option key={i.id} value={i.id}>{i.name} ({i.unit})</option>)}
          </select>
          {fields(ruleForm,setRuleForm,"最低庫存量")}
          <button className={actionStyle + " w-full"} disabled={busy}>儲存補貨規則</button>
        </form>
      </section>
      {recipe && (
        <section className="bg-white rounded-2xl p-4 border border-slate-200 space-y-2">
          <h3 className="font-bold text-sm">食譜缺料</h3>
          <p className="text-xs text-slate-600">{recipe.title}</p>
          <p className="text-xs text-slate-500">比對有效庫存與待購項目，缺少的食材預設一份，可手動修改數量。</p>
          <button className={actionStyle + " w-full"} disabled={busy}
            onClick={() => mutate("/suggest/recipe","POST",{ingredients:recipe.ingredients},r => r.added_count ? "已加入 " + r.added_count + " 項缺料" : "沒有新的缺料")}>將缺少食材加入購物清單</button>
        </section>
      )}
      <section className="bg-white rounded-2xl p-4 border border-slate-200 space-y-3">
        <h3 className="font-bold text-sm">待購買清單</h3>
        {!data.items.length && <p className="text-xs text-slate-400">目前沒有待購買項目</p>}
        {data.items.map(item => (
          <div key={item.id} className="border border-slate-200 rounded-xl p-3 space-y-2">
            <div className="flex justify-between items-center">
              <div><p className="font-bold text-sm">{item.name} · {item.quantity} {item.unit}</p><p className="text-[11px] text-slate-500">{item.category} · {sourceLabels[item.source] || item.source}</p></div>
              <button aria-label={"刪除 " + item.name} disabled={busy} onClick={() => mutate("/items/" + item.id,"DELETE",undefined,"已移除購物項目")} className="text-rose-500"><Trash2 className="w-4 h-4"/></button>
            </div>
            <div className="flex gap-2">
              <button disabled={busy} className="flex-1 text-xs bg-slate-100 rounded-lg py-2" onClick={() => { setForm({name:item.name,category:item.category,unit:item.unit,quantity:String(item.quantity)}); setEditing(true); itemFormRef.current?.scrollIntoView({behavior:"smooth",block:"center"}); }}>編輯數量</button>
              <button disabled={busy} className={actionStyle + " flex-1"} onClick={() => setPurchase({id:item.id, quantity:String(item.quantity),expiry_date:""})}>採買完成</button>
            </div>
            {purchase?.id === item.id && (
              <form className="space-y-2 bg-emerald-50 rounded-xl p-2" onSubmit={e => {
                e.preventDefault();
                mutate("/items/" + item.id + "/purchase","POST",{quantity:Number(purchase.quantity),expiry_date:purchase.expiry_date || null},"採買完成，已加入冰箱庫存",() => setPurchase(null));
              }}>
                <label className="text-xs">實際購買數量<input type="number" required min="0.001" max="100000" step="any" className={inputStyle} value={purchase.quantity} onChange={e => setPurchase({...purchase,quantity:e.target.value})}/></label>
                <label className="text-xs">到期日（可留空，由保存期限表估算）<input type="date" className={inputStyle} value={purchase.expiry_date} onChange={e => setPurchase({...purchase,expiry_date:e.target.value})}/></label>
                <div className="flex gap-2"><button type="button" onClick={() => setPurchase(null)} className="flex-1 text-xs rounded-lg border border-slate-200" disabled={busy}>取消</button><button className={actionStyle + " flex-1"} disabled={busy}>確認入庫</button></div>
              </form>
            )}
          </div>
        ))}
        <form ref={itemFormRef} onSubmit={e => save(e,false)} className="space-y-2 border-t border-slate-100 pt-3">
          <h4 className="font-bold text-xs flex gap-1 items-center"><Plus className="w-4 h-4"/>{editing ? "編輯購物項目" : "手動新增購物項目"}</h4>
          {fields(form,setForm,"待購數量",editing)}
          {editing && <button type="button" className="text-xs text-slate-600 underline" onClick={() => { setForm(blank); setEditing(false); }}>取消編輯</button>}
          <button className={actionStyle + " w-full"} disabled={busy}>儲存購物項目</button>
        </form>
      </section>
      <section className="bg-white rounded-2xl p-4 border border-slate-200 space-y-2">
        <h3 className="font-bold text-sm">最近採買紀錄</h3>
        {!data.history.length && <p className="text-xs text-slate-400">尚無採買紀錄</p>}
        {data.history.map(item => (
          <div key={item.id} className="flex items-center gap-2 py-2 border-b border-slate-100 last:border-0">
            <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0"/>
            <div className="flex-1 text-xs"><p className="font-medium">{item.name} · {item.purchased_quantity} {item.unit}</p><p className="text-slate-400">{item.purchased_at?.replace("T"," ")}</p></div>
          </div>
        ))}
      </section>
    </div>
  );
}
