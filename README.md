# Motion Forge · Phase 01

骨格を読み込み、動作を作り、編集後の接地・関節・時間の変化を検査する Python ライブラリと CLI。人型の自作 10 動作と連続動作 2 本、四脚・六脚を各 1 本同梱。生成には実測原本や外部 API を必要としない。

[公開版で比較](https://josh-temple.github.io/motion-forge/) · [BVH・JSON 編集](https://josh-temple.github.io/motion-forge/studio.html) · [2 動作をつなぐ](https://josh-temple.github.io/motion-forge/studio.html#motion=walk_stop&next=run_brake) · [視認テスト](https://josh-temple.github.io/motion-forge/review.html)

[検証報告](docs/REPORT.md) · [知見と次の実験](docs/KNOWLEDGE.md) · [取得目録・利用条件](docs/SOURCES.md) · [再実行](research/README.md) · [作業記録](docs/LOG.md)

## まず動きを見る

**動作名を知らずに試す場合**は一覧を読む前に [視認テスト](https://josh-temple.github.io/motion-forge/review.html) を開く。全 12 組を等速で再生し、動作の説明と自然さの判断を別々に記録できる。回答は端末内にだけ保存し、外部に送信しない。[保存と集計の手順](research/README.md#動作名を伏せた動画評価) を参照。

[比較画面](https://josh-temple.github.io/motion-forge/) では、映像を押して再生・一時停止。「連続再生」で選択中の動作から最後まで進む。通信量を抑えるため選択した動画だけ読み込む。「素材を保存」からその動作の比較 MP4 と自作 B の BVH、[通し映像](https://josh-temple.github.io/motion-forge/downloads/motion-forge-comparison.mp4) と [Blender 17 アクション](https://josh-temple.github.io/motion-forge/downloads/motion-forge-swing.blend) を取得できる。

[自作 14 本を一括取得](https://josh-temple.github.io/motion-forge/downloads/motion-forge-assets.zip)（約 3 MB）。Blender や編集画面用の BVH、接地の計画を含む JSON、名前付きの足先を持つ GLB を収録。GLB はメッシュを持たない。用途に合った形式を [収録内容](assets/EXCHANGE.md) で選べる。

**関節を動かして比較する**　[座って立ち上がるときの前傾](https://josh-temple.github.io/motion-forge/studio.html#motion=sit_rise&pose=1&frame=147&view=side&compare=1) と [胸から振り向く例](https://josh-temple.github.io/motion-forge/studio.html#motion=notice_turn&pose=1&frame=56&view=oblique&compare=1) は追加回転の前後で同じコマを開く。「閉じる」→「追加した回転を調整」で 1 件ずつ変更できる。「回転を追加」で局所軸・角度・開始・頂点・終了を選び、2 枚の姿勢を確認してから適用する。画面のコマは 1 始まりで、開始と終了では追加角が 0° に戻る。[動画と編集素材の ZIP](https://josh-temple.github.io/motion-forge/downloads/motion-forge-posture.zip)（約 1 MB）と [比較記録](research/POSTURE.md) も参照。

**ブラウザで 2 本つなぐ**　[歩いて止まる → 走って減速](https://josh-temple.github.io/motion-forge/studio.html#motion=walk_stop&next=run_brake) を開き、「2案比較」で再生。固定 0.30 秒と自動 0.60 秒の案を同じカメラ・時刻で見比べる。各案の速度差を押すと変化が最大のコマに移動し、関節を橙の点で示す。閉じて採用する案を選び、必要な範囲や速さを変えて「BVHを保存」または「JSONを保存」を押す。単体でも四隅のボタンで拡大できる。

対象は同梱の人型 10 動作から異なる 2 本、順番を含めて 90 組。固定案を維持した 29 組は比較ボタンを出さない。「制作計画を保存」で得る `.plan.json` は編集前の接続を [CLI で作り直すための手順](research/SEQUENCES.md#ブラウザ上での接続と比較)。手元のファイル同士の接続、[拾う → 運ぶ](https://josh-temple.github.io/motion-forge/studio.html#motion=pickup&next=carry) で手を荷物に固定する処理はブラウザには含まれない。

**編集した動きを検査する**　[ジャンプを逆順・1.25 倍速で検査](https://josh-temple.github.io/motion-forge/studio.html#motion=jump_land&first=30&last=146&mirror=1&reverse=1&speed=125&audit=1)。「編集後の検査」で最大回転差を押すと、左膝が橙色になり、元の 82 コマ目に移動する。床の高さを変えて接地を調べ、[検査レポート](research/CONTACTS.md#ブラウザで編集後を検査する) を保存できる。

**接地を残して再編集する**　「JSONを保存」は選択範囲と速さ、反転を適用した動作そのものを保存する。後で「編集」→「BVH・JSONを開く」で読み込める。配布 ZIP の `json/` も使える。足先の支持区間と出典、編集履歴を引き継ぐ。手元の BVH を JSON にする場合は元の単位を指定する。接地情報は手元の BVH からは復元できない。[形式と変換の範囲](docs/FORMAT.md#ブラウザでの受け渡し)。

オフラインではソースの ZIP を展開し、[viewer/index.html](viewer/index.html) をブラウザで開く。編集時にローカルの読み込みが制限された場合は「BVH・JSONを開く」で assets のファイルを選ぶ。下のコマンドで各画面を単体 HTML にもできる。単体版の各機能は通信不要で、別画面へのリンクとコマ共有は公開版につながる。

- 左から **R 実測抜粋 / A 自作の粗いキーポーズ補間 / B 自作の改善版**。上から正面・側面・斜め。同一動作内で縮尺とカメラを固定し、実時間で再生。緑は本人の左、頭部の短い棒は向きの目安。
- スマホでは B の斜めから開始。「A/B 比較」は縦画面で上下に拡大、「3 列」は実測を含めて並べる。「共有」で今の動作・視点・表示・コマ・速度を記録した URL をコピーできる。[走行停止の 17 コマ目を側面から比較](https://josh-temple.github.io/motion-forge/#motion=run_brake&view=side&track=ab&frame=17&rate=0.5)。
- 計測結果でピーク時刻を押すと近いコマに移動。先に動きを言葉にし、次に数値を見ると視認と測定を分けやすい。スペースで再生・停止、左右キーでコマ送り、Shift と左右キーで前後の動作を選べる。
- 「B を編集」で同時刻の自作素材を開く。[編集画面](https://josh-temple.github.io/motion-forge/studio.html) は 14 本の自作動作と手元の BVH・共通 JSON を端末内で処理する。ドラッグで回転、関節グラフで移動。「ここから」「ここまで」、速さ、左右反転、逆再生を設定し、編集結果を別ファイルに保存。カメラや追従は書き出しに含まれない。[編集上の注意と検査](research/README.md#ブラウザでの編集と配布検査)。
- 「関節・接地」で調べたい足の色帯を押し、橙の点とグラフで高さや水平速度を追う。「次へ」で支持予定が切り替わるコマに移動。[四脚](https://josh-temple.github.io/motion-forge/studio.html#motion=quadruped&view=top&frame=8) と [六脚](https://josh-temple.github.io/motion-forge/studio.html#motion=tripod&view=top&frame=8) は真上から見られる。同梱素材の設定は「編集リンク」で共有できる。手元のファイルは共有しない。
- [拾う → 運ぶ → 止まる](viewer/media/sequence.mp4) は自作同士の 2 列比較。8.53 秒の [BVH](assets/sequence.bvh) と [接続・把持の検査](reports/sequence.json) を収録。
- [振り向いて走り出す](https://josh-temple.github.io/motion-forge/#turn_run) は下記の指示による制作例。2 秒の比較を見たあと、[全体の 314 コマ目](https://josh-temple.github.io/motion-forge/studio.html#motion=turn_run&frame=314) で一歩目を確認できる。

|動作|CLI の名前|秒|実測の同系 / 対照|比較|自作 B|
|---|---|---:|---:|---|---|
|歩く・止まる|walk_stop|2.8|6 / 0|[MP4](viewer/media/walk_stop.mp4)|[BVH](assets/walk_stop.bvh)|
|走る・減速する|run_brake|2.2|7 / 0|[MP4](viewer/media/run_brake.mp4)|[BVH](assets/run_brake.bvh)|
|跳ぶ・着地する|jump_land|3.0|8 / 1|[MP4](viewer/media/jump_land.mp4)|[BVH](assets/jump_land.bvh)|
|気づいて振り向く|notice_turn|1.8|5 / 2|[MP4](viewer/media/notice_turn.mp4)|[BVH](assets/notice_turn.bvh)|
|座る・立ち上がる|sit_rise|3.2|5 / 1|[MP4](viewer/media/sit_rise.mp4)|[BVH](assets/sit_rise.bvh)|
|しゃがんで拾う|pickup|3.2|7 / 2|[MP4](viewer/media/pickup.mp4)|[BVH](assets/pickup.bvh)|
|持ち運ぶ|carry|3.2|4 / 3|[MP4](viewer/media/carry.mp4)|[BVH](assets/carry.bvh)|
|横移動・方向転換|sidestep|3.6|5 / 1|[MP4](viewer/media/sidestep.mp4)|[BVH](assets/sidestep.bvh)|
|つまずき・立て直し|stumble|2.1|3 / 4|[MP4](viewer/media/stumble.mp4)|[BVH](assets/stumble.bvh)|
|疲れた歩行|weary|4.0|5 / 4|[MP4](viewer/media/weary.mp4)|[BVH](assets/weary.bvh)|

CMU の [73 試行](src/motion_forge/data/study.csv) から 32,479 標本を分析。映像の代表 10 件を含む同系 55 件と、部分動作・反例等の対照 18 件。繰り返し演技を含み、人数には換算できない。探索時の振り向き、踏み直し、悲しげな歩行などを類例として採用した。意図や疲労の有無、荷物の重さは確認できない。

走行減速の追加試験では、上の 73 件と別の **19 試行**を使った。[肘の動きだけを変えた比較動画](viewer/media/elbows.mp4) と [検出方法・追試設定](research/BRAKING.md) を参照。通常の検索結果 73 件と追加試験は別管理。

また、[ショウジョウバエの 6 脚の位相](research/GAIT.md) を推定し、脚ごとの時間差を自作の別寸法の機構に移した。[比較動画](viewer/media/tripod.mp4) の最下段は真上からの投影。脚の支持が途切れる失敗と修正前後を含む。

## 使い始める

Python 3.11 以上。動画出力に FFmpeg の libx264、映像の照合に ffprobe が必要。Blender・Chromium・MuJoCo は対応する連携検査のみで使う。以下はリポジトリ直下の POSIX シェルで実行する。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
mkdir -p .local
motion-forge --help
motion-forge search 走る
motion-forge search walk_stop reference --kind measured
motion-forge generate walk_stop -o .local/walk.json
motion-forge inspect .local/walk.json --rig-only -o .local/body.rig.json
motion-forge report .local/walk.json --human --study walk_stop -o .local/walk-report.json
motion-forge convert .local/walk.json -o .local/walk.bvh
python -m research.viewer --portable ../motion-forge.html --review ../motion-forge-review.html --studio ../motion-forge-studio.html
python -m research.reel .local/ten-actions.mp4
```

`research.reel` では 10 動作を表の順に連結した 29.1 秒の無音 MP4 を作る。再圧縮せず、動作別の章と出典を付け、元の 873 フレームと照合する。FFmpeg と ffprobe を利用できる環境で、新しいファイル名を指定する。

検索は同梱の索引を使い、データを取得しない。正本は [共通形式の JSON](docs/FORMAT.md)。m・Y 上・正面 +Z・局所四元数 xyzw。BVH には接地マスク、ライセンス、編集履歴を格納できないため JSON を併存させる。外部 BVH を cm から読むときは `--scale 0.01`、Z 上・正面 −Y は `--z-up` を指定する。

### 短い日本語や動作 ID で組み立てる

```sh
motion-forge plan '0.8倍速で歩いて止まる→0.5秒静止→左右反転して振り向く→速く走って減速' -o .local/plan.json
motion-forge compose --plan .local/plan.json --audit .local/audit.json --require-clean -o .local/turn-run.json
motion-forge convert .local/turn-run.json -o .local/turn-run.bvh
motion-forge render .local/turn-run.json --view all --human --fps 60 -o .local/turn-run.mp4
```

`plan` は [決められた語彙](research/SEQUENCES.md#指示の書き方) を [編集可能な JSON](examples/turn_run.plan.json) に変換する。一般の会話文、新しい動作や道具の解釈には対応しない。`compose` は人型の自作動作を生成し、接続候補を比較して [選択内容](reports/turn_run.json) を残す。1 回で行うには `motion-forge compose --text '歩く→振り向く' --audit .local/join-audit.json -o .local/short.json`。指定した `--require-clean` は警告時に検査結果だけを書き、非ゼロで終了する。警告なしでも表現の自然さや衝突は目で確かめる。

出力側の 1 コマの回転上限が決まっていれば、例えば `compose` に `--max-step-deg 30` を追加できる。自動減速は行わない。[速度・歩幅と 6 種類の FPS の比較](research/SEQUENCES.md#全体検査と速度編集後の再検査) を参照。

### 実測例と照合する

`report --study 動作名` は、[同系の実測範囲](reports/profiles.csv) に対して、入力の値、最小、中央値、最大、試行数と位置関係を JSON の study.features に出す。日本語検索では `motion-forge search 拾う --kind measured` のように指定する。比較するときは表の CLI 名を使う。

```sh
motion-forge report assets/jump_land.bvh --study jump_land -o .local/landing.json
```

入力が持つ接地指定を使った通常の評価と、左右の足先から再推定する study を別々に保持する。上の BVH で通常の滑りは不明。同じ規則で推定した着地後の沈みは約 9.8 cm。同系 8 試行の範囲は 4.2〜11.2 cm。範囲外や内側というだけで自然さの優劣は決められない。[前提と制限](research/README.md#編集結果と実測範囲の照合) も確認する。

### 遊脚と接地を調整する

```sh
motion-forge generate run_brake -o .local/run.json
motion-forge swing .local/run.json --mannequin --audit .local/swing.json -o .local/smoothed.json
motion-forge edit .local/walk.json --stride 0.85 -o .local/short.json
motion-forge refine .local/short.json --mannequin --audit .local/decision.json -o .local/fixed.json
motion-forge render .local/short.json .local/fixed.json --human --view all -o .local/repair.mp4
motion-forge edit .local/walk.json --crop 0 145 --speed 0.9 --ramp-in 0.2 --ramp-out 0.3 --hold 0.25 --mirror -o .local/timed.json
motion-forge generate weary --tuning '{"weary_swing":6}' -o .local/quiet.json
motion-forge generate notice_turn --rotate Neck Y 15 31 55 80 -o .local/look.json
motion-forge report assets/walk_stop.bvh --human --markers LeftToeBase RightToeBase --contact-events -o .local/estimated.json
```

`swing` は接地指定のある JSON で、遊脚中の膝などの急変を抑える 8 案を比較する。採用時は status が smoothed になり、最大変位の関節と時刻を監査記録から調べられる。[3 例の脚部拡大](viewer/media/swing.mp4) と [36 条件での採否](research/SWING.md) を参照。単体 HTML では補正前後を幅 100 mm の側面図で拡大できる。

`--stride` はルート水平移動の倍率。接地を保つには再検査が必要。`refine` は最大 6 候補を同じ接地指定で比べ、急な回転、速度変化、変更幅などが許容範囲を超えると元の動作を残す。JSON の status と rejected を読む。[判定規則と限界](research/README.md#自動補正を再現する) を参照。元のマスクがない場合の推定には `--estimate-missing` が必要。

足滑りを調べるときは `--contact-events` で足ごとの支持区間、移動距離、ピークのフレームを出す。`--markers` と一緒に使うと、入力にある計画と推定結果を照合できる。[支持区間の読み方と 720 条件の検査](research/CONTACTS.md) を参照。[別の歩行記録での検証](research/PLATES.md) では、足のマーカーと床反力計を照合し、時刻のずれで推定方法の順位が逆転する条件も確認した。

`--rotate 関節 軸 角度 開始 頂点 終了` は編集前の 0 始まりのコマで指定。上の例は首の局所 Y 軸に対して 31 で 0°、55 で +15°、79 で 0° に戻る。複数回書くと上から順に適用する。支持中の子孫が動く指定は拒否する。支持情報がないときや身体の干渉は別途確認する。[比較実験と制約](research/POSTURE.md)

`--crop` は元の標本番号の半開区間。ランプは動作時間に対する割合、停止保持は秒。生成段階は `--stage block`、`pin`、`final`。視線軸 `--aim`、二節 IK `--ik`、正規化 `--normalize`、ループ `--loop` などは `motion-forge edit --help`、関節可動域は [Python API](src/motion_forge/kinematics.py) を参照。

### 動作をつなぐ

```sh
motion-forge generate notice_turn -o .local/turn.json
motion-forge match .local/walk.json .local/turn.json --overlap 0.30 --max-head 0.20 --checked --mannequin -o .local/candidate.json
motion-forge join .local/walk.json .local/turn.json --overlap 0.30 --mannequin -o .local/joined.json
motion-forge report .local/joined.json --human --transition 151 169 -o .local/join-report.json
motion-forge render .local/joined.json --human --view oblique -o .local/joined.mp4
python examples/carry_sequence.py --video --output .local/sequence
```

同じ骨格と FPS が必要。上の例は先頭 169 標本の末尾 18 標本を重ねる。接続候補の提案は自動適用しない。2 本のときに限り、`--trim-tail` と `--skip-head` で各端の短縮標本数を選べる。異なる動作を同じボードに描画するときは長さをそろえる。視点は front / side / oblique、3 視点の all と真上からの top。

`match --checked` は無短縮と短縮後の実際の接続を比較する。`--mannequin` は自作人型の両脚を補正する指定。短縮候補を勧めるときだけ status が suggest_trim になる。無短縮にも注意点があれば baseline_warnings が残る。条件を満たしても動作の冒頭が欠けないかを映像で確認する。[75 条件と検査方法](research/TRANSITIONS.md) · [短縮前後の 2 例](viewer/media/joins.mp4)

### 骨格を差し替える

```sh
motion-forge generate quadruped -o .local/quad.json
motion-forge generate tripod -o .local/six.json
motion-forge render .local/six.json --view side -o .local/six.mp4
motion-forge generate tripod --cycles 6 --leg-lags 0 .58 .13 .49 .09 .67 --duty .60 -o .local/offset.json
motion-forge report .local/offset.json --gait Left0Tip Left1Tip Left2Tip Right0Tip Right1Tip Right2Tip --period-range .52 1.12 -o .local/gait.json
python examples/robot_exchange.py .local/handoff
```

[Blender Python・GLB 書出し・asset-forge とのファイル交換・MuJoCo](docs/INTEGRATION.md) に例がある。Blender がある環境では `python -m research.library .local/motion-forge.blend` で 11 本を 1 リグにまとめ、再読検査できる。別の出力名で `--swing` を加えると、遊脚を補正した 6 本と、補正前後で共通の比較マーカーを含む [17 アクション版](docs/INTEGRATION.md#遊脚補正を含む-17-アクション版) を作れる。任意階層の FK と BVH を共通化し、人体固有の生成器・計測・描画はアダプターに分離した。四脚と六脚は機構の例。動物らしさの判定、実機制御、外部の asset-forge との接続、自由記述の指示の解釈、FBX と glTF の直接入出力は未検証または未実装。

## 検査と追試

```sh
python -m pytest -q
python -m ruff check .
python -m ruff format --check .
```

[研究用コマンド](research/README.md) に原本なしの再生成、任意取得、比較、検査の手順がある。通常のテストはオフライン。任意の `.[robotics]` 未導入時は該当モジュールをスキップする。独立レビューの対象は [資料](docs/SOURCE_REVIEW.md)、[コード](docs/CORE_REVIEW.md)、[動作名を伏せた比較](docs/BLIND_4.md)。AI による静止画列の評価で、人間の認識率は未測定。関節軌道から床反力・筋活動は推定していない。

## 出典と取り扱い

> The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.

CMU Graphics Lab のデータは Bruce Hahne の 2010 年 BVH 変換版から区間を切り出し、軸・長さ・床位置を合わせて集計と棒画への投影に使用した。100STYLE は Ian Mason、Sebastian Starke、Taku Komura（2022）の [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) の 1 例を単位変換して別途互換性検査に使用。[取得先、改変、条件と謝辞](docs/SOURCES.md) を参照。第三者の元ファイルは同梱しない。[自作 BVH](assets/README.md) に第三者のライセンスを適用したり、プロジェクト全体への一括許諾を付与したりしていない。
