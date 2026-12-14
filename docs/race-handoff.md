# 比賽交接：車上三圈 pilot（2026-12-14）

新對話、新組員從這裡開始讀。專案通則看根目錄 `AGENTS.md`、`track/AGENTS.md`、`docs/handoff.md`；這份只寫比賽衝刺這一天做了什麼、量到什麼、卡在哪。

## 2026-12-14 晚上：失誤的真正原因和目前的基準

**結論：晚上每一趟都在第一個彎失誤，主因是 pilot 看到的畫面慢了約 0.1 秒，不是輪胎。**

- racer 的鏡頭校正是一張一張做的（每張約 23 ms）。pilot 一開跑 Nano 就滿載，校正跟不上鏡頭，畫面開始排隊，排到管線滿為止，pilot 拿到的每一張都是舊的。錄影裡看得到：畫面每 100–160 ms 才進來一批（3–4 張擠在一起），沒有 pilot 時是每 33 ms 一張。
- 修正（`racer/src/jbot_racer/hardware/gst_camera.py`）：來不及處理時只留最新的一張。修正後 pilot 每 39 ms 拿到一張新畫面，最長 56 ms。
- 另外量到**左輪比右輪弱**：左右輪同樣給 0.20，車在 1.4 秒內往左偏到虛線離開畫面，膠帶輪胎和原胎都一樣。修正寫在車上的 `track/runs/wheels.json`（左 0.10、右 0.08；不在 git 裡，`calibrate-wheels` 會把它蓋回兩輪相同，跑完校正要再改回來）。機械原因還沒找。
- `calibrate-wheels` 量出來的前進和轉向係數不可信（原胎 13.5 / 3.6，膠帶 27.6 / 12.9，前一天原胎 21 / 13.1）；跑車只用到起轉功率。

| 編號 | 輪胎 | 設定 | 結果 |
| --- | --- | --- | --- |
| 修正前 | 膠帶、原胎 | `follow-tape-slow`，有左右輪修正 | 兩種輪胎都在第一個彎失誤 |
| **safe** | 原胎 | base .11 steer .049 slow .052 alpha .8 look 2.0，左右輪修正，racer 只送最新畫面 | **三圈 65.6 秒（22.2 / 21.7 / 21.7），0 失誤**；另一趟單圈 22.7 秒，0 失誤 |

| base .13 | 原胎 | 同上，base .13 | 三圈 60.7 秒，0 失誤 |
| **safe（現在的 preset）** | 原胎 | base .15 | **三圈 56.1 秒（18.8 / 18.4 / 18.8），0 失誤** |
| base .17 | 原胎 | base .17，slow 不變 | 第一圈 S 彎失誤：彎速太快 |
| boost .04 | 原胎 | base .15，直線加 .04 | 三圈 54.9 秒，0 失誤 |
| boost .08 | 原胎 | base .15，直線加 .08 | 前兩圈各 17.8 秒，第三圈一個左彎失誤 |
| **fast（前一版）** | 原胎 | base .15，直線加 .08，加上「急彎維持轉向」的修改 | **三圈 54.3 秒（18.7 / 17.9 / 17.8），0 失誤** |
| **fast（現在的 preset）** | 原胎 | base、steer、slow 全部乘 1.15（.1725 / .0563 / .0598），直線加 .08，`straight` .8 | **三圈 49.7 秒（17.0 / 16.5 / 16.2），0 失誤** |
| 乘 1.3，直線加 .08 | 原胎 | 同上，倍率 1.3 | 第一圈進最後一個左彎前直線太快，滑出外側綠線 |
| 乘 1.3，不加直線 | 原胎 | 同上，boost 0 | 三圈 53.5 秒，0 失誤，但 S 彎每圈原地轉 6 秒，比 1.15 慢 |
| boost .16 | 原胎 | base .15，直線加 .16 | 第一個彎就衝出去：進彎前來不及減速 |

都是手機開跑模式（`jbot-track race`）、俯視鏡頭錄影開著、pilot 在車上，每趟只改一件事。膠帶輪胎在修正後還沒重跑。

「急彎維持轉向」的修改（`pilot.py`）：|k| ≥ 1 的彎裡虛線離開畫面時，維持原本的轉向最多 45 幀（約 1.5 秒），不再 10 幀就判失誤；這期間對側、支持度低於 0.3 的投票當成別段路的虛線，不理它。

要再快，瓶頸是進彎前的減速：投票要到彎很近才看得到彎，直線衝太快就來不及。下一步是讓車知道自己在賽道的哪一段（`course.py` 的賽道地圖，直線加速、彎前提早減速），還沒上車測。

查問題的方法（之後照做）：一次只改一件事；第一次失誤就停車，不要讓它倒退，失誤後面的次數是連環失誤，不能拿來比較；先看錄影裡 `frame` 的時間戳是不是每 33–40 ms 一張。

## 目標與規則

- 固定海報賽道，**連續三圈總時間**最短，原地起跑。
- 只要**車身中心在跑道內**（兩條綠線之間）就算合法，可以壓過中間的虛線、可以切彎。
- 比賽時不能用筆電遙控：**pilot 必須在車上跑**（現在已經是）。
- 一開始說好只能改相機；之後使用者在黑色輪胎上貼了膠帶，需要確認這樣是否符合規則。
- 比賽大約在 2026-12-15。

## 兩種跑法（都在 `main`，用參數選）

原本的三個分支（`feat/track-race-fastest`、`feat/track-race-latest`、`feat/track-course-map`）都已經合進 `main`，之後一律在 `main` 上開發，不再用這三個分支。

| 跑法 | 指令 | 內容 | 實車成績 |
| --- | --- | --- | --- |
| **循跡（零失誤）** | `follow --laps 3`，只給參數 | 跟著虛線，零失誤優先；含輪子加速限制，直線加速和 `reach` 預設關閉 | 三圈 **55.5 秒**（h15，18.6 / 18.2 / 18.7），0 失誤；加輪子限制 56.3 秒 |
| **賽道地圖（衝速度）** | 先 `follow --learn course.json`，再 `follow --laps 3 --course course.json` | 分段記住賽道，直線加速、難彎提前減速 | 還沒上車測 |

不加 `--course` / `--learn` 時，賽道地圖完全不起作用，所以改地圖不會影響循跡版的成績。改感知或 `Gains` 會同時影響兩種跑法，要先用循跡版驗證。

最快版的指令（在車上執行）：

```
.venv/bin/jbot-track --racer 127.0.0.1 follow --seconds 150 --laps 3 \
  --base 0.15 --steer 0.049 --slow 0.052 --alpha 0.8 --look 2.0
```

跑完會印一行 JSON：`seconds`、`losses`（失誤次數）、`crossings`（每次通過起跑線的累計秒數，`crossings[2]` 就是三圈總時間）。

## 這一天改了什麼（`track` 套件）

- **pilot 搬到車上跑**：遮罩改在 240x180 的俯視圖上算，投票變快約 4 倍（Nano 上每幀 13–15 ms，迴圈約 28 Hz）。
- **數圈**：偵測起跑線的棋盤格（`Vote.start_line`），`--laps N` 跑完第 N 圈、過線 1 秒後自動停車。起跑時車子下面那條線不算，過線至少要相隔 5 秒才算一圈。如果車跑出海報、前面是深色地板，也不會被誤判成過線。
- **急彎維持轉向**（`HOLD_TURN`）：|k| ≥ 1 的彎道中，如果某一幀看不到虛線，就沿用原本的曲率，不要翻向外側。白色島的偵測照舊：連續 10 幀看不到虛線就停車倒退。
- **相機姿態**：`ground.py` 用俯角 34.5°、高度 0.90。相機被動過、又調回大約 35° 之後重新量的。**鏡頭只要再動到，就要重新量**（見下面「工具」裡的 `measure.sh`）。
- latest 分支另外加了：
  - `Gains.rise`：每個輪子的指令上升速率上限，1.5/秒；下降不限。law 0 的內輪最多停住，不會反轉。（來自另一個「輪子打滑」對話的 patch。）
  - `Gains.boost` / `Gains.straight`：直線加速，預設 0，也就是關閉。
  - `Gains.reach`：弧線離虛線多遠還算「貼著虛線」，預設 0.35。調大就會切彎、轉得比較平滑。

## 實車成績（都是三圈、pilot 在車上、steer 0.049、alpha 0.8）

| 編號 | 設定 | 三圈時間 | 失誤 |
| --- | --- | --- | --- |
| r13 | base .13 slow .045，還沒有 HOLD_TURN | 73.5 | 4 |
| h13 | 同上，加 HOLD_TURN | 71.4 | 3 |
| h13b | 同上，重跑 | 59.6 | 0 |
| **h15** | **base .15 slow .052** | **55.5** | **0** |
| h17 | base .17 slow .059 | 89.2 | 13 |
| s13 | base .13 slow .065（彎道減速更多） | 100.9 | 15 |
| l13 | base .13 look 2.4 | 77.1 | 5 |
| 以下套了輪子 patch | | | |
| p15s | base .15 steer .05 slow .025（彎道少減速） | 沒跑完 | 45，卡在最急的左彎 |
| u15 | h15 的設定加 unknown .15 | 56.3 | 0 |
| u17 | h17 的設定加 unknown .15 | 78.8 | 7 |

一次失誤（停車加倒退）大約多花 2–3 秒，所以**零失誤比衝速度重要**。目前在 base 0.15 是穩的，0.17 會開始失誤。

## 已知問題

1. **失誤都集中在同兩個左彎**（沿著海報邊緣，乾淨的一圈裡大約第 10 秒和第 18 秒的位置）。過程是：轉彎開始得太晚（曲率還停在 0），接著曲率一下拉到 −1.9 到 −2.3，內側的虛線離開畫面，投票翻成往外側，車就壓過外側綠線。HOLD_TURN 減少了這種情況，但沒有完全解決。
2. **`slow` 不能降**：彎道少減速的話，外輪太快，最急的彎轉不過去（p15s）。
3. **拉長前瞻（`look`）沒有用**：離線重播顯示，開始轉彎的時間點不會提前，因為鏡頭左右看不到更遠的彎。
4. **`reach` 是比較有希望的方向**：用兩圈乾淨的錄影離線重播，reach 0.6 讓九成時間的 |k| 從 1.46 降到 1.26，曲率總變化量少 22%，白色島的偵測不受影響。**還沒上車驗證。**

## 車子現在的狀態

- 使用者在黑色輪胎上貼過膠帶。貼著的時候，兩輪 0.2–0.3 的功率只能讓車前進 1–2 公分，那段期間量到的起轉功率不能用。
- 之後**膠帶已經拆掉，車又能跑了**（使用者透過另一個對話說的，還沒有在這邊重新驗證過）。
- 上表的成績是貼膠帶之前量的。

接下來的測試順序：

1. 把輪胎擦乾淨（可能有殘膠），再用 `deadband.sh` 重量起轉功率。如果不是約 0.07，就改 `control.py` 的 `DEADBAND`。
2. 把 `main` 部署到車上，從起跑線原地起跑，基準和學習一起跑：
   `follow --laps 3 --seconds 120 --learn course.json --log ref.steps.json`，參數用 h15 那組。
   學習只會記錄、不會改參數，所以跑出來的三圈時間可以直接跟 55.5 秒比；第 2、3 圈會學成賽道地圖。如果印出 "the laps disagree"，把 log 交給做地圖的那個對話看。
3. 編輯 `course.json`：
   - 第 0 段（起跑線後的長直線）：`boost` 0.1、`brake` 0.3。
   - 第 2、12 段：`boost` 0.05。
   - 把 max-duty 設成 0.4。
   - 然後跑 `follow --laps 3 --course course.json --log map1.steps.json`。
4. 比較總時間和失誤次數。`segment` 是 null 的地方，就是地圖跟丟的位置。只有在零失誤的情況下才繼續加 boost。
5. 另外比較 `--reach 0.6` 和 0.5（轉彎比較平滑），轉彎穩定之後再試 base 0.17。

## 怎麼操作

- 車：`jetbot@192.168.50.232`，主機名稱 nano-4gb-jp45，JetPack R32.5。這台筆電的 SSH 金鑰已經放上車了。`sudo` 要密碼，請使用者自己輸入，不要代打。
- racer 是車上的開機服務（systemd user service `jbot-racer`），參數存在車上的 `~/jbot-racing/racer.env`，目前是 `--max-duty 0.6`。
  - 重開機或當掉都會自己起來。
  - `just racer-deploy jetbot@IP` 之後會用新程式碼自動重啟。
  - 要換參數：`just racer-start jetbot@IP --max-duty 0.7`。
  - 看 log：`just racer-log jetbot@IP`。
  - 不要再用 `nohup` 或手動啟動第二個 racer，會搶相機。
- `just racer-deploy` 現在也會把 `station/`、`track/`（車上的 pilot）同步上車，但 `track/runs` 不會動。
  - 2026-12-14 部署前，車上的 `track/src/jbot_track/control.py` 有一個沒推上 git 的改動：`DEADBAND` 是 0.09（main 上是 0.07）。
  - 部署後已經手動改回 0.09，車上的行為沒變。
  - 部署前的備份在車上 `~/track-station-backup-20261214.tgz`。
  - 這個值請推上 main，或寫進 `track/presets.json` 的某個 preset；否則下次有人 deploy 就會被蓋回 0.07。
- 手機可以直接開跑：
  - App 的 Race 頁面列出 `track/presets.json` 裡的 preset，選好 preset、圈數、要不要錄影，然後按 Start。
  - racer 會在車上跑 `jbot-track race`：
    1. 先等車子放到起跑線後面（看到起跑線約 0.5 秒）；
    2. 倒數 3 秒；
    3. 開始跑，即時回報圈數、單圈時間、失誤次數。
  - 停止、急停、或開跑的手機斷線，都會立刻停車。
  - 新策略或新參數：在 `track/presets.json` 加一筆再 deploy，手機重連後就會出現。
- 部署 track 到車上：`tools/deploy_track.sh`。它把 wire、station、track 打包用 ssh 傳到 `~/jbot-racing`，再跑 `uv sync --no-dev --locked`。
- 在車上開跑：`tools/run_pilot.sh 標籤 延遲秒數 最長秒數 圈數 [參數...]`，例如：
  `run_pilot.sh h15 2 150 3 --base 0.15 --steer 0.049 --slow 0.052 --alpha 0.8 --look 2.0`
  它用 `setsid nohup` 跑，SSH 斷線也不會停。結果用 `ssh jetbot@IP cat jbot-racing/track/runs/標籤.out` 看；每一步的紀錄在 `runs/標籤.steps.json`。加 `--record 標籤` 會在車上錄影，錄影在 `~/jbot-racing/racer/var/runs/`。
- 每趟跑完車會停在線後 1 秒的位置。下一趟開跑前，讓它自己倒退回去：在 `station/` 執行 `uv run jbot-station --racer 192.168.50.232 drive -0.2 -0.2 --seconds 1.0`，再用 `snap` 拍一張確認 `start_line` 是 True、`best_dash` 大於 0。如果停在棋盤格太後面（best_dash 是 0），連續 10 幀沒有虛線會被當成開進白色島。
- 工具都在 repo 外面的 `C:\Users\User\Documents\Claude\Jetbot_racing\tools\`：
  - `deploy_track.sh`、`run_pilot.sh`：部署和開跑。
  - `measure.sh`、`measure_loop.sh`：用起跑線那段直路估相機的俯角和高度。
  - `deadband.sh`：量起轉功率。
  - `analyse_run.py`：把錄影重播成每幀的投票結果。
  - `variants.py`：離線比較不同的投票參數。
  - `sheet.py`：把畫面拼成縮圖表。
  有些腳本把暫存資料夾的路徑寫死了，用之前先改成自己的。
- 三趟乾淨的三圈紀錄（h13b、h15、u15）在 `C:\Users\User\Documents\Claude\Jetbot_racing\logs\`。

## 平行進行中的工作

另一個 Claude 對話（「輪子打滑精準度問題」）正在做**學習式賽道地圖**：

- 從起跑線開始數路段（直線、左彎、右彎）。
- 用 `follow --learn course.json` 跑一趟學習，用 `follow --course course.json` 比賽：直線加速，已知的難彎提前減速。
- 已經做好，現在在 **`main`** 上（原本的 `feat/track-course-map`）。新增 `course.py`，`pilot.py` 和 `cli.py` 各加一點掛勾。68 個測試通過，**還沒上車測**。
- 三趟舊紀錄每一圈都切成同樣的 15 段：S L S L S R S L S R S L S L S（S 是直線，L 左彎，R 右彎）。
- 輪胎貼了膠帶，每段長度都會變，要**重新學習**：在起跑線原地起跑，跑 `follow --laps 3 --seconds 120 --learn course.json`。
- 然後編輯 `course.json`，給直線段加 `boost` / `brake`，給那兩個難彎降 `base`。
- 比賽用 `follow --laps 3 --course course.json`。max-duty 至少要 base + boost + 0.07 + 轉向。
- 用舊輪胎學出來的參考檔：`C:\Users\User\Documents\Claude\Jetbot_racing\course-h15-draft.json`。原始 patch：`..\course-map.patch`。

## 還沒決定的事

- 比賽當天怎麼在不用筆電的情況下啟動 pilot：現在是用 SSH 啟動，`setsid` 之後就跟筆電無關了。要確認這樣是否符合規則；不行的話，需要車上的按鈕或開機自動啟動。
- 貼膠帶的輪胎是否符合「只能改相機」的規則。
