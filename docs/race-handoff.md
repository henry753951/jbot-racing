# 比賽交接：車上三圈 pilot（2026-12-14）

新對話、新組員從這裡開始讀。專案通則看根目錄 `AGENTS.md`、`track/AGENTS.md`、`docs/handoff.md`；這份只寫比賽衝刺這一天做了什麼、量到什麼、卡在哪。

## 目標與規則

- 固定海報賽道，**連續三圈總時間**最短，原地起跑。
- 只要**車身中心在跑道內**（兩條綠線之間）就算合法，可以壓過中間的虛線、可以切彎。
- 比賽時不能用筆電遙控：**pilot 必須在車上跑**（現在已經是）。
- 一開始說好只能改相機；之後使用者在黑色輪胎上貼了膠帶，需要確認這樣是否符合規則。
- 比賽大約在 2026-12-15。

## 兩個分支

| 分支 | 內容 | 實車成績 |
| --- | --- | --- |
| `feat/track-race-fastest` | **最快的 0 失誤版** | 三圈 **55.5 秒**（18.6 / 18.2 / 18.7），0 失誤 |
| `feat/track-race-latest` | 上面那版，再加三個 commit：輪子加速限制、直線加速（預設關）、`reach`（切彎） | 輪子限制：56.3 秒、0 失誤，跟之前差不多；另外兩項還沒上車測 |
| `feat/track-course-map` | latest 再加學習式賽道地圖（另一個對話做的） | 還沒上車測 |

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

## ⚠ 車子現在的狀態（先處理這個）

使用者在黑色輪胎上貼了膠帶。之後量到：

- 單輪起轉：左輪大約 0.08–0.11 才明顯在動；右輪到 0.11 都只有一點點動。單輪原地轉的時候，停著的那顆輪胎被膠帶黏住、要在地上搓，所以這個數字不準。
- 兩輪一起 0.08、1 秒：有動一點點。
- **兩輪 0.2、0.8 秒，或 0.3、0.5 秒：車只前進大約 1–2 公分**。貼膠帶前，0.22 左右就能一圈 18 秒。

racer 狀態正常：沒有急停，max_duty 0.6，指令都有送出去。所以要先確認機械部分：膠帶有沒有磨到車殼或輪框、把手輪子是不是轉得順、電池是不是沒電了（今天跑了很多趟）。**在這件事解決之前，所有成績都不能拿來跟上表比。**

解決之後的測試順序：

1. 用 `deadband.sh` 重量起轉功率，如果不是約 0.07，就改 `control.py` 的 `DEADBAND`。
2. 用最快版的參數跑三圈，當作基準。
3. 同樣的參數加 `--reach 0.6`，再試 0.5。
4. 轉彎穩定之後，再試 base 0.17，或 `--boost 0.1`（boost 預設只在 |k| < 0.4 時作用）。

## 怎麼操作

- 車：`jetbot@192.168.50.232`，主機名稱 nano-4gb-jp45，JetPack R32.5。這台筆電的 SSH 金鑰已經放上車了。`sudo` 要密碼，請使用者自己輸入，不要代打。
- racer 已經在車上跑，max_duty 是 0.6。如果重開，請用 `just racer-start jetbot@IP --max-duty 0.6`，不然會掉回 0.3。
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
- 已經做好，在分支 **`feat/track-course-map`**（以 `feat/track-race-latest` 為基礎）。新增 `course.py`，`pilot.py` 和 `cli.py` 各加一點掛勾。68 個測試通過，**還沒上車測**。
- 三趟舊紀錄每一圈都切成同樣的 15 段：S L S L S R S L S R S L S L S（S 是直線，L 左彎，R 右彎）。
- 輪胎貼了膠帶，每段長度都會變，要**重新學習**：在起跑線原地起跑，跑 `follow --laps 3 --seconds 120 --learn course.json`。
- 然後編輯 `course.json`，給直線段加 `boost` / `brake`，給那兩個難彎降 `base`。
- 比賽用 `follow --laps 3 --course course.json`。max-duty 至少要 base + boost + 0.07 + 轉向。
- 用舊輪胎學出來的參考檔：`C:\Users\User\Documents\Claude\Jetbot_racing\course-h15-draft.json`。原始 patch：`..\course-map.patch`。

## 還沒決定的事

- 比賽當天怎麼在不用筆電的情況下啟動 pilot：現在是用 SSH 啟動，`setsid` 之後就跟筆電無關了。要確認這樣是否符合規則；不行的話，需要車上的按鈕或開機自動啟動。
- 貼膠帶的輪胎是否符合「只能改相機」的規則。
