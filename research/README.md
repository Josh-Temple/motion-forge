# 実測研究の再実行

[利用条件・謝辞](../docs/SOURCES.md) を確認。通常のテスト、生成、ビューア再生は取得不要。以下はリポジトリのルートから実行する。取得先は固定コミットの公開ファイルだけ。キャッシュは既定で Git 対象外の .local/。外部保管の場合は CMU コマンドの両方に同じ `--cache /path/to/cache` を渡す。

```sh
python -m research.corpus fetch
python -m research.corpus analyze
python -m research.check_style --fetch
```

最後は 100STYLE 例の独立検査。既存ファイルなら `--input path/to/Swimming_FW.bvh` でオフライン実行できる。取得失敗、SHA-256 不一致、形式変更時は中断し出典を再検証する。動画再生成だけなら `fetch --references-only` が使える。

- CMU は [選定表](../src/motion_forge/data/study.csv) の first から last **両端含む**（0 始まり、0 は追加 T ポーズ）。実際のフレーム間隔 .0083333 を公称 120 Hz とする。1 単位 = 0.0254 / 0.45 m [根拠](../docs/SOURCE_REVIEW.md)。開始 100 ms の左右股関節の差の中央値から初期正面を +Z に揃え、初期 XZ を原点へ。左右 ToeBase 高の窓内 2 パーセンタイルを床の代理とした。床位置が既知のデータではない。
- 初回 82 候補と追加 9 候補からバイト一致の重複、動きが小さすぎる例、別動作中心の窓などを除いた目的抽出。reference は動画で使用、peer は同系の試行、context は向き・高さ・演技等の対照または部分動作。採用は 73 ファイル、32,479 標本。うち reference 10、peer 45、context 18。全て異なるファイルだが観測の独立性や網羅性を仮定しない。
- 追加調査では未採用だった 143_11 / 143_13 の運搬区間を再選定。91_18 では探索しながら向き直る場面を、142_05 / 142_15 では方向を変えず歩く区間を採用した。142_02 / 142_03 の原ラベルは Clumsy。前傾や横揺れを伴う踏み直しを棒画で確認して回復の類例とした。実物に足を引っ掛けたという根拠はない。115_01 / 115_04 の腰主体の持ち上げは対照例。86_09 / 86_10 は座位が高く複合動作を含むため除いた。
- [measured.csv](../reports/measured.csv) は各窓で計算。回転差は最短四元数差、局所差には未計測指等も含む。body_world は Hips, Neck, Head と左右 Arm/ForeArm/Hand/UpLeg/Leg/Foot/ToeBase 17 関節の世界姿勢。骨長誤差は基準オフセットとの差、並進チャンネルのある骨でも増える。角加速度は隣接する局所回転差の角距離 × fps²。ピークのフレームは窓内 index。
- 接地候補は ToeBase 高 ≤ 35 mm、平滑化した鉛直速度の絶対値 ≤ 0.30 m/s、60 ms 以上継続。水平速度で選別しない。接地連続ペアの水平距離×fps を全足でプール。stance_path は 1 区間の累積、侵入は全時刻、浮きは接地中の正の高さ（負は 0）。不明は空欄。滑りと本物の蹴り出しや旋回が混ざる。最大無支持時間は両端で接地候補に挟まれた区間。pre_dip は先頭から離地前の最低根まで、post_contact_drop は着地候補から 0.4 秒内の最大沈み。ジャンプ以外の真の離着地時刻とは解釈しない。
- 膝は伸展 0° の幾何角、体幹傾斜は Hips→Neck と鉛直のなす角。頭はローカル +Z、肩は肩線法線の水平投影。方位ピークは展開・平滑化後の最大変化速度時刻で、鉛直付近では不安定。root_start/end は両端 0.25 秒の水平平均速さ、root_recovery は末尾 0.25 秒の平均高と窓全体最低高との差。手首間隔や傾斜だけで荷重、力、筋活動、意図を判定しない。

The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.
