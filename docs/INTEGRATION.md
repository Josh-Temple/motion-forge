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
- [実行結果](../reports/blender.csv) は単体 10 本と合成 1 本の全自作 BVH、全フレーム、End Site 以外の 21 関節。読み込み時と GLB の TRS 再構成時で関節中心の成分最大誤差を比較する。末端軸・スキン変形は検証外。Heel は子を持たず Blender が表示用の長さを補うため zero length node の警告が出る。Draco ライブラリがない環境ではメッシュ圧縮不能のログも出る。いずれも実際の出力と照合する。
- FBX の自動入出力、Blender の UI 操作、既存リグのスキニングは未実装。直接 GLB を読む汎用 API は提供しない。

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
