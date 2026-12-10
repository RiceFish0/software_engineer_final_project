# software_engineer_final_project

1. 檢查資料夾結構與環境變數檔（.env）
   
展開抓下來的專案資料夾，確認裡面包含哪幾類核心檔案：

    後端目錄（常見名稱為 backend、server 或在最外層）：尋找 requirements.txt 與 main.py（或 app.py），若是 Node.js 則會看到 package.json 與 server.js / index.js。
    
    前端目錄（常見名稱為 frontend、client 或在最外層）：尋找 package.json、index.html 與 src/ 資料夾。
    
    環境設定檔：檢查資料夾內是否有 .env.example（或 .env.template）。若有，複製一份並重新命名為 .env，填入對應的 API Key（例如 Gemini API Key）或資料庫連線字串。
    
    驗證： 確認前後端資料夾的名稱與位置，且 .env 檔案（若有需要）已建立在對應目錄下。

2. 終端機 1：安裝相依套件並啟動後端
   
在 VS Code 按 Ctrl + ` 開啟終端機，進入後端資料夾（若後端檔案就在最外層，略過 cd 指令）：

情況 A：看到 requirements.txt（Python FastAPI）

PowerShell
    
    cd 後端資料夾名稱
    
    pip install -r requirements.txt
    
    python -m uvicorn main:app --reload --port 8000
    
    (若主程式檔名為 app.py，請將 main:app 改為 app:app；若裡面是 Flask 專案，則改執行 python app.py。)

情況 B：看到後端 package.json（Node.js）

PowerShell

    cd 後端資料夾名稱
    
    npm install
    
    npm run dev
    
    (若顯示 Missing script: "dev"，改執行 npm start 或 node index.js。)
    
    驗證： 終端機印出 Uvicorn running on [http://127.0.0.1:8000](http://127.0.0.1:8000) 或伺服器監聽埠號訊息，且沒有紅字錯誤。

3. 終端機 2：安裝套件並啟動前端網頁
   
保留剛剛跑後端的終端機不要關閉，點擊終端機右上角的 + 開啟第二個終端機視窗，進入前端資料夾執行：

PowerShell
    
    cd 前端資料夾名稱
    
    npm install
    
    npm run dev
    
    (若專案是用舊版 Create React App 建立而非 Vite，改執行 npm start。)

    驗證： npm install 完成並產生 node_modules 資料夾，接著畫面顯示本機網址（如 http://localhost:5173），用瀏覽器開啟後能正常顯示網頁畫面。

