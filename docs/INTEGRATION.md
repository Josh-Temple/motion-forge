# Blender / asset-forge 境界

## BVH → Blender 4.3.2 → GLB

空のバックグラウンドプロセスでのみ実行する。出力先は存在しないファイルを指定する。

```sh
blender --background --threads 2 --factory-startup --python-exit-code 1 \
  --python examples/blender_import.py -- assets/jump_land.bvh \
  --blend .local/jump.blend --glb .local/jump.glb
python -m research.check_blender
```

- Blender の BVH と glTF 2.0 アドオンが必要。前者で STICK 表示のアーマチュアと Action、後者で非圧縮のアニメーション付き骨階層を生成する。メッシュは付かず、メッシュしか描画しないビューアでは見えない。BVH の長さ m、Y 上、+Z 正面を Blender の (X, -Z, Y) に変換。外部 BVH は先に convert で共通化する。
- BVH の最初のサンプルは Blender の frame 1。GLB は `export_anim_slide_to_zero` で時刻 0。Blender に取り込んだ後は `bpy.context.scene.frame_set(i)`、`obj.matrix_world @ obj.pose.bones[name].head` で実空間の関節位置を参照できる。例の `import_motion` は上記関数を使う前の読み込み部分。
- [実行結果](../reports/blender.csv) は単体 10 本と合成 2 本の人型、四脚、六脚を合わせた自作 BVH 全 14 本の 2,983 標本。End Site を除き順に 21、11、15 関節。読み込み時と GLB の TRS 再構成時で関節中心の成分最大誤差を比較する。末端軸・スキン変形は検証外。Heel は子を持たず Blender が表示用の長さを補うため zero length node の警告が出る。Draco ライブラリがない環境ではメッシュ圧縮不能のログも出る。いずれも実際の出力と照合する。
- FBX の自動入出力、Blender の UI 操作、既存リグのスキニングは未実装。直接 GLB を読む汎用 API は提供しない。

## 14 本の BVH・JSON・GLB を一括で使う

[公開パック](https://josh-temple.github.io/motion-forge/downloads/motion-forge-assets.zip) と [収録仕様](../assets/EXCHANGE.md)。メッシュを持たないアニメーション付き骨格で、形状だけを描くビューアには映らない。Blender の GLB 読み込み時は先にシーンを 60 fps にしておく。BVH からのインポートはフレーム 1、GLB の最初のキーは 0。

```sh
python -m research.handoff .local/motion-forge-assets.zip --report reports/transfer.csv
```

- 自作の各クリップを生成し直し、配布 BVH と位置を照合。JSON は接地計画と出典を含む。原本や第三者の骨格を含めない。スキーマ、指示の計画、各ファイルのハッシュを含む索引を同梱。
- 通常の GLB 書出しでは BVH の End Site に別のノードが付かない。特に多脚の足先は End Site なので、中間関節だけの検査では接地の情報が欠ける。パック作成時は、葉ボーンのローカル +Y 方向、末端までの距離だけ離した子ノードを付加。JSON と同名を付け、アニメーションの extras に 0 始まり、終了を含まない支持予定の区間を入れる。時間と軌道のバイナリ部分は維持する。この処理は同梱のリグと Blender 出力に限定する。
- [全標本の照合](../reports/transfer.csv) は glTF の各ノードの変換行列を再構成し、次に別プロセスで [Blender に再読](../examples/blender_glb_audit.py) して、親ボーンの先の Empty と関節中心を照合。全 14 本の最大成分差はそれぞれ 0.00147 mm 未満、0.00211 mm 未満だった。ボーンの表示用の長さ・ロールや再インポート時の追加表示オブジェクトは接地判断に使わない。

## 11 動作の Blender ファイルを作る

```sh
python -m research.library .local/motion-forge.blend --report reports/library.csv
```

新しいファイル名を指定する。Blender 4.3.2 で動作確認した。[作成スクリプト](../examples/blender_library.py) は骨名・親・基準行列・60 fps の一致を確かめ、アーマチュア 1 個を残す。11 アクションに Fake User とフレーム範囲を設定。別の Blender プロセスでスクリプト自動実行を無効にして開き直し、全アクションの全標本を選択し [21 関節の位置を検査](../reports/library.csv) した後にファイルを渡す。評価はアーマチュアまで。ビューの実機操作と他バージョンでの読み込みは未検査。

開いた時点では「11 sequence」が選択されている。スペースキーで再生し、アクションエディターで切り替える。単体で繰り返すときはシーンの終了フレームを対象に合わせる。開始はすべて 1。最終フレームはファイル内のテキスト「Motion Forge - Actions」または上の CSV で確認できる。指先等の End Site はボーンとして数えない。シーンにカメラやレンダリング用のメッシュは入れていない。

### 遊脚補正を含む 17 アクション版

```sh
python -m research.library .local/motion-forge-swing.blend --swing --report reports/library_swing.csv
```

01〜10 は元の動作。11〜16 は [遊脚の補正](../research/SWING.md) を 60 Hz で採用した 6 本で、名前が `_swing` で終わる。開いたときは 17 sequence。比較するには下表のフレームへ移動し、アクションエディターで補正前後を切り替える。各ペアの両アクションに同じポーズマーカーを保存した。ファイル内のテキストにも位置を記載。呼び出し側で再生範囲を変える際はアクションの長さに合わせる。

|動作|前 → 後|Blender フレーム（先頭 1）|最大差の関節|位置差 mm|
|---|---|---:|---|---:|
|歩行停止|01 → 11|56|左膝|.58|
|走行減速|02 → 12|34|左膝|3.59|
|跳躍|03 → 13|84|左膝|7.59|
|振向き|04 → 14|62|右膝|1.82|
|横移動|08 → 15|101|右膝|1.34|
|立て直し|09 → 16|38|右膝|10.79|

[再読結果](../reports/library_swing.csv) は 3,205 標本 × 21 関節。各アクションの世界位置の成分最大差は 1.24×10⁻⁶ m。さらに前後ペアについて、再読後の位置差ベクトルと BVH 化前の自作データでの位置差ベクトルを全標本・全関節で突き合わせた。差のノルムの最大値は 0.00025 mm 未満。マーカーの時刻と関節名も読み直した。補正前後が同じ姿勢になっていないことを検査するための比較であり、視認性の証明には使えない。

## ファイルで受け渡す

既存 asset-forge の仕様・接続は未検証。別リポジトリや外部サービスに書き込まない。交換相手が次の契約に合わせられる場合の一例。

1. 入力は m・Y 上の [共通形式](FORMAT.md)、BVH、または骨格専用 JSON。骨格専用は version が `motion-forge-rig/1`、space と rig は共通形式と同じ。仮想根、固有名、基準姿勢、左右・末端の扱いを事前に決める。
2. 対応表はソース名をキー、ターゲット名を値とする JSON。根を必ず含める。スケール・腕脚の長さ・関節軸は対象から再計算する。回転差だけでは足位置を保てないため、接地と手目標はリターゲット後に再評価する。
3. 出力の正本は JSON。DCC 用 BVH と外部検査用 JSON レポートは派生物。実測の出典や利用条件は別途保持する。

```sh
python examples/robot_exchange.py .local/handoff
motion-forge generate walk_stop -o .local/handoff/source.json
motion-forge inspect .local/handoff/source.json --rig-only -o .local/handoff/source.rig.json
motion-forge retarget .local/handoff/source.json .local/handoff/robot.rig.json \
  .local/handoff/mapping.json --travel-scale 0.8 -o .local/handoff/transfer.json
motion-forge edit .local/handoff/transfer.json \
  --plant L_UpLeg L_Leg L_Foot L_ToeBase --plant R_UpLeg R_Leg R_Foot R_ToeBase \
  -o .local/handoff/repaired.json
motion-forge report .local/handoff/repaired.json
```

[仮想機構の数値](../reports/robot.json) は Python 例の結果。CLI の既定 fade は 0.08 秒、Python 例は 0.10 秒。ロボットの実機パラメータ、自己衝突、トルクや制御の安全性を扱わない。

## 多脚

`multiped.step_cycle` は体幹を移動させたクリップ、脚ごとの Limb・位相・基準接地点、周期、支持率、進行距離、持上げ高を受ける。例は平面 +Z 移動の対角ペアと交互三脚。種ごとの骨格、末節の形、可動軸、足場追従は差し替える。簡略な二節脚で実際の犬やハエの解剖・歩容を検証したものではない。

## MuJoCo の浮遊根とヒンジ

`motion_forge.robotics.hinge_clip(model, qpos, fps=60, sites=..., scale=...)` はコンパイル済みの単一ツリーと等間隔の姿勢列を受け取る。実験用依存は `pip install -e '.[robotics]'`。追加データを使わない [最小テスト](../tests/test_robotics.py) でも座標軸、複数回転軸と可動域を確認できる。

- 入力は +X 前、+Y 左、+Z 上、根の四元数 wxyz。位置 XYZ を YZX、回転 wxyz を yzwx へ並べ替え、基準姿勢との差を算出。各リンクの原点を通るヒンジを宣言順に合成する。可動域は入力で照合し、超過はエラー。軸と相対範囲を meta.hinges に残す。後の任意の編集で機構の可動域まで自動保持する保証はない。
- 非根のスライド、偏心ピボット、球関節は対象外。複数ヒンジを一つの回転に合成すると、BVH だけから個々の角度を一意に戻せない。実機や制御コマンドへの変換は提供しない。
- [G1 と Go2 の結果](../reports/menagerie.json) は MuJoCo 3.17.0。固定 XML の幾何描画、アクチュエータ等を除外し、足球中心をサイトに置き換えた。G1 は walk_stop の骨盤・つま先と足の向きから足裏 4 点ずつを、Go2 は対角歩容の端点から 4 点を設定。機構に合わせて左右幅と前後の基準位置を変更した。各脚のヒンジを可動域付き最小二乗で各時刻に解き、前時刻を初期値にした。球中心高さの基準は半径、G1 の支持点は前の 2 点ずつ。未達は反復上限・局所解・姿勢拘束でも起こる。
- [FlyBody の結果](../reports/flybody.json) は 1 cm = 0.01 m、120 Hz、181 標本。質量がない骨格だけをコンパイルするため慣性の仮下限を入れた。脚の 66 軸を小振幅で動かし、左右と前後で位相を変えて全リンクの位置・姿勢を照合。床と支持マスクを設定せず、接地や生体らしさを合格と判定しない。
- 3 モデルとも検査するのは運動学。時刻積分、接触力、安定性、衝突、筋活動、実機での再生可能性は検証していない。
