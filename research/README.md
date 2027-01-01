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

## 補正と合成の比較

```sh
python -m research.diagnostics
python -m research.benchmark --assets
python -m research.profiles
python -m research.edits
python -m research.compare
python -m research.check_video
python -m research.peaks
python -m research.viewer
python -m research.check_blender
```

- diagnostics は CMU 全 73 件を使う。compare と check_video、peaks は代表 10 件を使う。これら 4 コマンドでは上記と同じ `--cache` 指定が可能。他のコマンドは実測原本不要。compare は H.264 エンコード可能な FFmpeg、check_video は ffprobe も必要。Blender の条件は [連携例](../docs/INTEGRATION.md)。
- [diagnostics.csv](../reports/diagnostics.csv) は 73 件と自作 A/B の主要 17 関節で、角速度の 99 パーセンタイル、最大の関節と時刻、両手・足指 4 関節を外した最大値を併記。wrist_forward_sd は肩から手首までのベクトルをルート局所に戻した Z 成分について、標準偏差の左右平均。root_x_range は初期正面に対する横方向幅、root_path_per_s は水平経路長 / 秒。接地高さ 20 / 35 / 50 mm だけを変え、支持ペア数・平均滑り・無支持候補を比較。extra / missed は左右別のマスクの計画外支持・見逃し標本数の合計。実測の正解は不明。
- [profiles.csv](../reports/profiles.csv) は reference と peer を同じ重みで扱う試行別の最小・中央値・最大と、動画の R / A / B の比較。n は欠測を除いた試行数、group_n は同系試行数。A/B の跳躍イベントを実測と同じ 35 mm 規則で計算し直す。head_lead は肩の方位変化ピークから頭の同ピークを引く。正なら頭が先にピークに達した。選定範囲内にあるかどうかを品質合否に使わない。
- [edits.csv](../reports/edits.csv) は 10 種の A と、ルート X または Z の幅が 0.6 m 以上の B に 0.85 / 1.15 倍の歩幅変更を施した 12 例。各入力に対し原状態、左右個別の plant、両脚同時の stabilize を **同じ支持マスク** で検査。汎用の固定手法の差を観察し、制作段階の比較と分ける。
- [transitions.csv](../reports/transitions.csv) は 5 組を 60 Hz で 2 / 9 / 18 / 30 / 45 標本重ねた 25 例、各 3 手法。両端を含む長さ n の補間にかかる時間は (n−1)/60 秒。重なり [start, stop) と前後 0.1 秒の範囲で最大位置差・回転差・速度変化・接地残差を算出。速度変化は各点の隣接区間の世界速度ベクトルの差のノルム。単位 m/s、標本間隔に依存。whole_ は範囲外を含む全体の最大値。sole は左右の ToeBase、同末端、Heel 6 点。plant は全編、stabilize は接続とそこにかかる支持区間および周辺を補正。両者は作用する範囲も異なる。2 標本はほぼ直結の負例。
- prototype と iteration1 は作業途中の記録で、再生には [作業記録](../docs/LOG.md) の該当時点のコードが必要。既定のスクリプトは過去の数値を更新しない。

[支持区間とピークの診断](CONTACTS.md) に接地指定と同じ時間軸での照合、検出器・床高・標本化を変えた 720 条件、ビューアへのピーク時刻の反映手順を記載。

[BMC 歩行 2 試行の比較](PLATES.md) は別途 `python -m research.plates --fetch --out .local/plates`。原本は .local/bmc に置く。2 回目からは --fetch を省略できる。

[遊脚の急変に対する補正](SWING.md) に二階差分、二節の脚を解き直す方法、候補ごとの棄却基準を記載した。60 fps の脚部動画と拡大図は元の A/B 比較から独立して再生成できる。

Blender で補正前後の 6 組を比べる場合は [17 アクション版の再生成と再読](../docs/INTEGRATION.md#遊脚補正を含む-17-アクション版) を参照。

## スマホ表示の再検査

```sh
python -m pip install -e '.[viewer-test]'
python -m research.check_viewer --chromium /usr/bin/chromium
python -m research.check_review --chromium /usr/bin/chromium
python -m research.viewer --portable ../motion-forge.html --review ../motion-forge-review.html --studio ../motion-forge-studio.html
```

Chromium は H.264 対応版。テスト中だけ 127.0.0.1 の一時ポートで viewer を配信し、ディレクトリ版と埋め込み版の両方で再生と操作を確認する。単体 HTML の出力先はリポジトリ外を指定。端末のプレビューアがスクリプトを無効化する場合は、動画単体または通常のブラウザで確認する。

## ブラウザでの編集と配布検査

自作動作の計画は [合成の手順](SEQUENCES.md) を参照。`python -m research.showcase --video` は [指示の例](../examples/turn_run.plan.json) から 60 fps の連続動作を作り、四脚・六脚の BVH と合わせて 3 本を書き出す。さらに、同梱 14 本の全関節位置を照合してから [支持区間の別表](../viewer/support.js) を生成する。BVH の End Site だけは親名に __end を付けた名前を使う。再生成前に単体と拾って運ぶ例を用意する。

[スタジオ](../viewer/studio.html) のタイムラインは素材の全コマを 1 から表示。数値欄の開始・終了を両方含む。MP4 の 30 fps と自作 BVH の 60 fps のコマは、先頭時刻をそろえた上で変換する。例えば比較の 17 コマ目は編集の 33 コマ目。逆向きに戻るときは最も近い比較コマに丸め、映像の終了位置を超えないようにする。編集結果を自動的に比較用の映像へ反映する機能はない。

- BVH 同士の編集は Y 上・+Z 正面と仮定。ヘッダー、ボーン順、チャンネル順、数値の長さ単位を保持。変換済みの姿勢を保存する。速さ変更は標本数を維持し Frame Time を割る。0.25〜2 倍。秒数は最初と最後の標本時刻の差。開始時刻のルート位置は素材のまま。逆順の妥当性やループ端、床・衝突は補正しない。
- 左右反転は対応する Left / Right 名、対称なオフセット、同一の親子構造が必要。BVH では左右のチャンネル順も一致させる。X 位置と Y / Z 回転の符号を変えて左右を交換。自作 14 本では Python の反転と照合。手元の素材の利用権と単位は各自で確認する。手元の BVH はアップロードしない。ファイル選択の上限と操作は画面下の「使い方とファイルの扱い」を参照。
- カメラを回し、関節、表示量、確認時刻を選べる。高さは世界 Y、水平速度は素材全区間の XZ 位置の中央差分（端点は片側）から計算する。床高・接地・力を実測した値ではない。緑の範囲の外も表示する。書き出す区間に限定するには [編集後の検査](CONTACTS.md#ブラウザで編集後を検査する) を開く。逆順、速度調整後のコマとピークも確認できる。
- 「関節・接地」から部位別の計画に移動。帯を押すと時刻と部位を同時に選び、追従表示の橙の点とグラフが切り替わる。「前へ」「次へ」は全脚の支持切替を素材順にたどる。反転時は計画も左右を交換する。手元のファイルには同名のものでも同梱の計画を適用しない。共通 JSON はファイル自身の contacts を使用する。
- [共通 JSON の読込と保存](../docs/FORMAT.md#ブラウザでの受け渡し) は編集後の接地マスクと来歴も対象。外部ファイル名を出典に追加しない。CLI の制作計画、検査レポートは動作の JSON とは形式が違う。
- つなぐ機能の対象は同梱の未編集の人型 10 動作。画面上の 2 つの選択欄で前後を決め、中央の矢印で入れ替える。「単体へ」は左の素材に戻る。「2案比較」は 61 組で利用でき、計画の採否、手動の確認方法と制約は [接続試験](SEQUENCES.md#ブラウザ上での接続と比較) に記載した。
- 編集内容と取り消し履歴は同じ画面の素材ごとにメモリで保持する。リロードやページ移動で消える。手元のファイルは直近の 1 本のみ。同梱素材で「編集リンク」を使うと ID、現在位置、開始・終了、速さ、反転・逆再生、カメラ、関節・測定量を URL に記録できる。検査欄が開いていれば床の設定も含める。ファイル選択時にはこの操作を出さない。URL は公開情報として扱う。

以下はローカル検査用。FFmpeg、Blender、Chromium と viewer-test 依存を使用する。公開用の出力先は新規ディレクトリをリポジトリ外に指定。配布用のビルドと検査は GitHub 設定を変更せず、push もしない。

```sh
python -m research.check_studio --chromium /usr/bin/chromium
python -m research.check_exchange --chromium /usr/bin/chromium
python -m research.pair_bank --check
python -m research.check_pairs --all --chromium /usr/bin/chromium
python -m research.check_access --chromium /usr/bin/chromium
python -m research.check_flow --all --chromium /usr/bin/chromium
python -m research.pages ../motion-forge-site
python -m research.check_pages ../motion-forge-site --chromium /usr/bin/chromium
```

`research.check_exchange` は同梱 14 本を編集し、保存した JSON を再編集して両形式で出力。Python で生成した JSON も開き、全コマ、接地、出典、履歴、単位、不正ファイルの拒否と復帰を照合する。`--zip /path/to/motion-forge-assets.zip` で実際に配布した JSON に差し替えられる。任意の Node.js がある環境では pytest で回転特異点や異なる基準姿勢も検査する。

`research.check_access` は比較・接続・編集・視認テストで 17 状態をキーボード操作し、3 画面幅で見出しやフォーカス、外部通信の有無を検査する。任意で `--axe /path/to/axe-core/axe.min.js` を追加するとローカルの axe-core も実行し、違反と要確認を区別する。検査時の版は 4.10.3。コードはサイトに含めない。通過はアクセシビリティ規格への適合や実機動作を保証しない。

公開候補は [対象一覧](pages.py) の 64 ファイル。3 画面、静的スクリプト・スタイル、比較動画、自作 BVH と接続用の差分、出典、加工した通し映像と Blender ライブラリ、[自作 14 本の ZIP](../assets/EXCHANGE.md) と [関節編集の ZIP](../assets/POSTURE.md) だけを使用する。素材の生データ、回答 JSON、調査用キャッシュ、端末のファイルを入れない。ソースの版を参照するため、確定したコミットで生成する。GitHub Pages は gh-pages のルートを参照。通常の機能ブランチの更新では変わらない。公開時はライセンス台帳と対象の差分を確認し、ビルド結果と対象コミットを照合する。

[区間を指定した関節回転](POSTURE.md) の 2 例は `python -m research.check_turns` で検査する。単体 HTML と配信版の同時再生、設定の変更・取り消し、共有、支持情報がある入力、未対応リンク、書き出しと再検査を含む。`--site /path/to/motion-forge` を渡すと配信版の検査対象を生成済みの公開用ディレクトリに変える。比較 MP4 2 本は ZIP に入れ、ページ表示時には取得しない。

## 動作名を伏せた動画評価

[review.html](../viewer/review.html) または動画埋め込み版を、動作名や測定表を見る前に開く。練習試行や人間の回答は同梱していない。画面で動作名と対応表を隠す簡易テストで、ファイル名やソースコードを調べれば内容が分かる。通常の比較画面で「動作名を隠す」を使った場合は並びが固定のため、別の手順として扱う。

1. 毎回、10 動作の A/B を 5 組ずつ左右逆に割り当てる。狭い画面では上下に並べる。同一 A/A と B/B を異なる動作で 1 組ずつ入れ、同じ動作を連続させずに全 12 組を提示。1 本の動画の 2 列を同じ描画時刻から切り出す。実測列は見せない。
2. 初期視点は斜め。全編を 1 回以上見ると回答可能。視点を変えた再生も可能。名付けの自由記述、自然さの選択（1・差は不明・2）、その確信度を別々に記録する。姿勢を見て答えにくければ「不明」とする。初期設定では確定済みの回答もメモリにのみ保持し、再読み込みで消える。「再読み込み後もこのタブで再開する」を選ぶと確定済みの自由記述を含む回答と出題順を sessionStorage に一時保存する。中断中の組は最初から再生。中止・回答の消去・全問終了で一時保存を削除する。端末の共有時は一時保存を選ばない。
3. 全問後に各組の対応を開示し、JSON を端末に保存できる。個人情報を入力しない。他者に頼む場合は目的、保存と利用の範囲に先に同意を得る。生の回答は Git に追加せず、作業ツリー外で管理する。送信、参加者追跡、端末識別は行わない。

```sh
python -m research.ratings ../responses/*.json
```

[集計](ratings.py) は phase01-ab-1 の完全な回答を検査し、同一内容の二重入力を拒否する。10 動作別の A / B / 不明、確信度、提示順ごとの選択位置を数え、同一動画の対照を A/B 選好から除く。集計に自由記述は含めない。名付けの評価には原文を別に検討し、対象物、意図、動作の混同を明示する必要がある。セッション数から人数や独立性は分からない。対照も含め、選好に正解率を付けない。

`research.check_review` では 390 px の単体 HTML と 1366 px の一時 HTTP 配信で各 13 回再生し、画面の非開示、再生速度、対照の画素一致、中止、保存・再読・集計を合成回答で検査。再開後の順序・既存回答・完了時の削除も確認。320 px では通信エラーと再試行、途中停止、空白入力、中止、初期設定での一時保存なしを検査。テスト結果を視認データに混ぜない。

## 接続候補と連続動作

[接続が仕上がってからの検査](TRANSITIONS.md) では、CLI の `match --checked` を使った短縮案の採否と、15 組の 75 条件を確認できる。比較動画の左が無短縮、右が元の短縮候補。最初の 2 秒と次の 2 秒は別の動作である。

- [alignment.csv](../reports/alignment.csv) は上記と同じ 25 条件で、後半クリップの先頭を最大 0.8 秒短縮できる場合の候補を選び、stabilize 後の実際の検査値を記録した。コストは重なりの中点で水平位置をそろえ、世界位置の二乗距離平均＋0.1² × 世界速度の二乗距離平均＋0.08² × 共通支持マスク不一致率の平方根。単位 m。0.1 秒、0.08 m は探索時の仮重み。共通のマスクがない場合は第 3 項を省き、contact_mismatch は null。片側の余白まで含めた速度の急変や、動作の意味を最適化するものではない。
- `python examples/carry_sequence.py --video --output .local/sequence > reports/sequence.json` で自作合成例を再生成。BVH は assets/、MP4 は viewer/media/ にコピーしてから映像・Blender の全数検査を行う。単体 HTML にはこの動画も含む。合成例の比較は 2 列。実測 10 例の 3 列比較とは分ける。

## 追試と視認評価

```sh
python -m research.calibration
python -m research.blind .local/paired
python -m research.blind .local/final --final
```

[第 2 修正](../reports/iteration2.csv) の設定から 1 因子ずつ変えた [30 条件](../reports/calibration.csv)。paired_candidate は前版と上下を伏せて比較した案、selected は結果を検討した後の採用値。単位や設定は [生成器](../src/motion_forge/authoring.py) の Tuning を参照。estimated_landing_drop は実測と同じ検出器で最長無支持区間後の沈み込みを調べた値。跳躍以外では離着地の物理的な意味を仮定しない。hand_leg_min は同側の手首・手先から大腿・下腿の軸への最短距離。腕振りの指標は diagnostics と同じ。調整用に見た系列を外部検証データとして扱わない。

blind はラベルを含まない 12 時点×3 視点の画像列を作る。上の第 1 コマンドで計測後、第 2 コマンドで候補と前版、第 3 コマンドで公開 A/B と同一入力の対照を再現する。採点者はスクリプト・ファイルの対応や結果表を見る前に画像番号ごとに所見を記入する。

## 任意の機構検査

[追加資料の条件](../docs/SOURCES.md) を確認後、測定時と同じ版の MuJoCo を使う場合の手順。最初の取得だけ `--fetch` を付ける。既存ファイルはハッシュ照合する。

```sh
python -m pip install -e '.[robotics]' 'mujoco==3.17.0'
python -m research.robots --fetch > reports/menagerie.json
python -m research.check_fly --fetch > reports/flybody.json
```

robots の `--cache` は unitree_g1 と unitree_go2 サブディレクトリの親、check_fly の `--input` は fruitfly.xml のパス。固定した公開 XML のみを取得。可視化アセットと実機用のファイルはダウンロードしない。座標変換と条件は [連携例](../docs/INTEGRATION.md) を参照。

## 自動補正を再現する

`python -m research.guardrails` で [判定結果](../reports/refine.csv) を再生成。人工的な 2・4・6 脚の床支持を対象に同一入力のマスクを固定する。12 件の無編集対照、10 件の block、移動のある 8 件×歩幅 2 条件、10 件の 24 Hz 再標本化。1 件あたり最大 6 候補。採用件数は制約を満たした入力数であり、自然さの正解率ではない。

1. `refine` は 3 標本未満または連続した接地が 0 組なら insufficient_samples、平均滑り ≤ 0.000001 m/s なら already_stationary として元の軌道を返す。他の不具合がないとは判断しない。BVH のマスクは明示指定した場合だけ最初に一度推定する。
2. 遊脚点の軌道、または修正ベクトルの二階差分を罰する。平滑化時間 20 / 45 / 80 ms。軌道の後 2 条件だけ膝伸び切りを避ける 10° の余裕、他は 0°。最短の二節脚の全長 L の 10% までルートを下げる。初期の支持区間の最大累積水平移動、足裏侵入、浮きの最大値を E として、関節位置の変更上限は min(0.2 L, 2 E + 0.001 L)。`--max-edit` で m を指定できる。
3. 平均滑りの改善が 0.000001 m/s 以下なら却下。滑り p95、区間の最大累積移動、骨長誤差の増分は各単位で 1e−7、侵入・浮きの増分は 0.1 mm まで許容する。全編の最大速度変化、最大局所角速度、ルート最大加速度の増加率は既定 5%（`--max-growth`、丸め余裕 1e−7）。合格候補を平均滑り（小数 6 桁）、変更幅、最大速度変化の昇順で選ぶ。selected は 0 始まり。全滅なら kept_input で軌道を維持する。
4. 初期実装 [863b546](../reports/refine_prototype.csv) は軌道そのものだけを平滑化し、上限が脚長だけに依存した。微小な補正にも遊脚の大幅な書換えが起きた。新しい判定でも、別の場所に大きな既存ピークがあると局所的な悪化を見逃し得る。支持の意味、接続部、見た目は別に確認する。閾値はこの実験の編集方針で、種や機体の安全基準ではない。

[走行の追加検査](BRAKING.md) は本体 73 試行と別の 19 ファイルを対象にする。走行の肘角を変える自作動画を再生成する場合は `python -m research.elbows --video viewer/media/elbows.mp4`。check_video はこの追加動画も照合する。

## 多脚の歩行周期・支持の比較

[六脚歩行の位相と支持の検査](GAIT.md) に歩行記録 1 例と、原本不要の手続き生成 60 条件を分けて記録した。動画 16 本を再生成するときは、`python -m research.tripod --video viewer/media/tripod.mp4`、`python -m research.checked --video viewer/media/joins.mp4`、`python -m research.swing --video viewer/media/swing.mp4`、`python -m research.showcase --video` も実行してから `research.check_video` で照合する。

## 編集結果と実測範囲の照合

`motion-forge report INPUT --study ACTION` または [compare](../src/motion_forge/study.py) を使う。人体の共通関節名、m、床 Y=0（変更は `--floor`）、初期正面 +Z を前提とする。任意のリグの一般検査は `--study` を省く。対応する意味と長さの関節を確認してから測る。入力を読み替えたり、FPS、体格、切り出し長を自動でそろえたりしない。

- `study.takes` は同系の試行のみ。`features` は項目ごとの値、測定できた件数 n、同系の総数 group_n、範囲、中央値、関係を返す。小数第 8 位で比較し、below / within / above / unavailable のいずれか。対照を含めずに事前集計した [数値](../src/motion_forge/data/ranges.json) を同梱。CMU の軌道や外部取得は不要。
- `--human` の有無にかかわらず study 内では足指付け根 2 点に公称 35 mm の同一規則を適用。予定と推定を混同しない。推定支持ペアがない場合は跳躍中の滞空等を判定しない。初期 0.1 秒の股関節の左右軸から正面を推定し、+Z とのずれが 10° を超える場合は世界 X 幅を比較対象から外す。これは本ツールの取り扱い基準で、人体の許容角ではない。頭や肩がほぼ回っていない場合も先行秒数を欠測にする。
- 不確かな床高、身体比率、速度、路面、演技、抽出範囲と FPS の違いは値を変える。例えば小さな滑りを実測中央値まで増やす操作には根拠がない。許容範囲への一致を目的関数にしない。

```sh
python -m research.profiles
python -m research.check_study
```

最初は数表から範囲・配布用 JSON を再構成する。2 番目は 73 試行分のキャッシュが必要。照合時に `--cache` が使える。実測 441 項目と自作 20 本を照合し、丸めの許容差を 1.1×10⁻⁸ とした。自作側の検査は通常の pytest に含む。
