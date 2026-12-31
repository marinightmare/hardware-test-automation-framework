# 硬體測試自動化框架

用 JSON 定義測試案例，透過 adapter 取得資料、判斷結果，再輸出可供 CI 或面試展示的證據。

## 重現展示

在專案目錄執行 `python -m pip install .`，再執行下列命令。使用 Python 3.11 以上。

```bash
hwtest --suite examples/server-suite.json --mock examples/server-fixture.json --out out/demo
```

用瀏覽器開啟輸出目錄中的 `index.html`。

## 程式如何運作

runner.py 驗證案例並呼叫 adapter。probe.py 負責唯讀 Linux 觀測。cli.py 將每次嘗試與結果輸出為 JSON、CSV、HTML 和 JUnit XML。

## 面試展示

TC-014 的 87°C 超過 80°C 上限，重試仍 FAIL。兩次紀錄均保留。TC-015 沒有風扇證據，所以標示 UNKNOWN。

可以用以下問題練習說明。重試為何要保留第一次失敗？分母只計有判定結果的案例時，如何解讀通過率？Mock 與實體測試的適用範圍是什麼？

此作品由 AI 協助開發。範例展示採用合成或模擬資料，請依個人參與程度說明。
