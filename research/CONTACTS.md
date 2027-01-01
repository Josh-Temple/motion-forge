# 支持区間の診断と接地推定の感度

[支持区間の API](../src/motion_forge/contacts.py) · [全 720 条件](../reports/contact_events.csv) · [比較動画のピーク時刻](../reports/peaks.csv) · [検証報告](../docs/REPORT.md)

マーカーと床反力計での [歩行の照合](PLATES.md) は別実験。ここで扱う設計上の支持開始と、足のどこかに荷重がかかる時刻は異なる。

## まず区間を調べる

```sh
mkdir -p .local
motion-forge generate weary -o .local/weary.json
motion-forge report .local/weary.json --contact-events -o .local/plan.json
motion-forge report .local/weary.json --contact-events --markers LeftToeBase RightToeBase -o .local/estimated.json
motion-forge report .local/weary.json --contact-events --markers LeftToeBase RightToeBase --contact-rule .035 .10 .06 -o .local/slow.json
```

`--contact-events` で contact_events に足先ごとの区間が並ぶ。既定では入力が持つ床支持マスクを使用。`--markers` を加えると選んだ部位の接地を高さと鉛直速度で推定する。計画を指定できない BVH でも使える。元の接地情報があれば mask_agreement で照合する。入出力で全指定点の対応が取れない場合は null。比較用の `--study` 内では既定の推定規則を維持する。

- start、stop は 0 始まりの半開区間 [start, stop)。open_start、open_end は区間がクリップ端に接していることを表す。sample_span_s は最初と最後の標本の時刻差。計算に使う水平移動ベクトルは支持区間両端を越えない。
- slide_path_m は足先の水平経路の累積長、displacement_xz_m は始点から終点までのベクトル。往復した足先を見逃さないように分けた。root_path_m は同じ期間の骨格ルートの水平経路長。1 標本だけの支持では速度と経路は未定義。高さの最小と最大は床を 0 として計測。
- slide_peak_m_s は最大水平速度、slide_peak_frame はその差分の**後側**の標本番号。映像では 30 fps に丸めて終端内の最も近いコマに移る。元の値は R が 120 Hz、A/B が 60 Hz。比較表の平均滑りと区間内の最大速度は別の統計量。主要 17 関節の最大世界角速度の地点も同じ時刻基準で示す。ピークが大きくても実際の足滑りや関節の破綻と断定しない。
- 接地開始は 0→1、終了は 1→0 の切替後の標本。左右、開始、終了を別々に処理し、古いものから 100 ms 以内の対応を一度だけ使う。時刻差は推定−基準。端の外側の切替を補完しない。対応数と未対応数を両方確認する。複数の切替が近い場合は最小誤差の対応を保証しない。
- 支持の重なり both、計画外 extra、計画の見逃し missed、両者で非支持 neither を標本単位で数える。precision は both / (both + extra)、recall は both / (both + missed)、IoU は both / (both + extra + missed)。分母が 0 の値は null。pooled は足先ごとの標本を合算した結果。人の実測の接地に対する精度は不明。

疲れた歩行 B では、既定推定の開始が計画より中央値で 83 ms 早く、終了は 83 ms 遅かった。右足先 [114, 173) で経路長 46.66 mm。172 番で高さ約 14.75 mm、水平速度約 .622 m/s。ビューアの「計測結果」から B の右足先 2.87 秒を選ぶと 86 コマ目（0 始まり）で確認できる。浮き始めた足を支持と判定することが滑りの一因になった。

## 推定規則を変えた追試

自作の 10 動作 × 2 段階 × 24 / 60 / 120 Hz × 3 通りの床設定 × 4 規則。各 FPS で再生成した。粗い A は約 5 Hz の標本に落とすので、FPS でキーの位置も変わる。計画マスクを基準にして検出器の挙動を比較し、実測の正解とは区別した。特に A は計画上の支持中にも足が動く。

下表は 60 Hz、床の設定が設計どおりの 0 m の場合。10 動作で分子と分母を合算した IoU。長い支持を含む動作の寄与が大きい。

|規則|高さ mm / 鉛直速度 m/s / 最短 ms|A 計画外 / 見逃し|A IoU|B 計画外 / 見逃し|B IoU|
|---|---|---:|---:|---:|---:|
|baseline|35 / .30 / 60|438 / 84|.8266|151 / 8|.9416|
|low|10 / .30 / 60|137 / 122|.9044|141 / 8|.9451|
|slow|35 / .10 / 60|111 / 341|.8316|22 / 22|.9830|
|tight|5 / .10 / 40|42 / 352|.8493|22 / 19|.9842|

- B の疲れた歩行で slow は計画外 59→15 標本、滑り推定 .03557→.00102 m/s。A の全体では見逃しが増えた。検出器の変更だけで足の動きは変わっていない。これを動作品質の改善に数えない。
- 60 Hz で仮定した床を設計より 10 mm 下に置くと tight は B の計画支持 2,573 標本を全て見逃した。支持がなければ滑りは null。既定は baseline のままとした。
- 同じ床で low の高さ閾値は物理座標の 0 m と重なる。初版は FK 後の微小な正負だけで判定が分かれ、B では計画どおりの検出が 583 標本だった。高さと鉛直速度の上限の比較にそれぞれ 10⁻⁹ m、10⁻⁹ m/s の丸め幅を加え 2,557 標本に回復。変更されたのは低く設定した床での low のみで、主比較の集計は変化しなかった。
- 次は正解時刻付きの資料で再検査する。床面の推定誤差、足底形状、傾斜、スタイル、センサーのノイズが異なる場合への外挿は未検証。

## 再実行

```sh
python -m research.contact_events
python -m research.peaks
python -m research.viewer
```

1 行目は外部データ不要。2 行目は CMU の代表 10 ファイルを使用し `--cache` 指定可。3 行目は集計から画面用データを再生成する。取得・表示条件は [ライセンス台帳](../docs/SOURCES.md) を参照。

> The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.
