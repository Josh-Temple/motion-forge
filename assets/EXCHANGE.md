# Motion Forge · 自作モーション 14 本

人型の単体 10 本と連続動作 2 本、対角の脚を同期させた四脚と交互に 3 脚を動かす六脚を収録。すべて手続き生成で、実測の原本、第三者のリグやメッシュ、音声を含まない。新たな利用許諾をこのファイルで付与しない。配布元の利用条件を確認すること。

[編集画面](https://josh-temple.github.io/motion-forge/studio.html) · [コードと利用条件](https://github.com/Josh-Temple/motion-forge/tree/phase01/motion-research)

## ファイルの選び方

- `bvh/` は Blender の BVH インポーターやブラウザの「BVH・JSONを開く」で使う。60 fps、m、Y 上、正面 +Z。Blender のシーンも 60 fps に合わせる。多脚の足先は End Site で、BVH 自体に末端の名前や接地予定は保存されない。
- `json/` は ブラウザと Python の編集・計測用。骨格、全標本、接地の計画、生成履歴を含む。対応する `clip.schema.json` を同梱。試行例は `motion-forge report json/turn_run.json --human`。接地は作者の指定で、接触センサーの計測値ではない。
- `glb/` は glTF 2.0 のアニメーション付きノード階層。メッシュは付かず、形状だけを描くビューアでは見えない。時刻 0 が先頭。Blender 4.3.2 から出力した骨の先に、JSON と同名の End Site を子ノードとして付加した。ボーンの軸や順序は異なるため、関節名とワールド位置で照合する。独自の注釈は `animations[0].extras.motionForge` に置き、`supportRanges` は 0 始まりで終了コマを含まない。読み込み先によっては注釈が失われる。
- `turn_run.plan.json` と `plan.schema.json` は人型の連続動作の作り方。Motion Forge の CLI で `motion-forge compose --plan turn_run.plan.json -o example.json --audit audit.json` を実行すると、停止、静止、振り向き、走行減速を生成し、接続候補を比較できる。
- `index.json` にコマ数・FPS・接地部位・末端名と、索引自身を除いたファイルの SHA-256 を記載。秒数は (コマ数 − 1) / fps。複数の形式で同じ動作を収録している。

## 動作名

|ID|内容|
|---|---|
|walk_stop / run_brake|歩行停止 / 走行減速|
|jump_land / notice_turn|跳躍着地 / 振り向き|
|sit_rise / pickup / carry|着座と起立 / 拾う / 持ち運ぶ|
|sidestep / stumble / weary|横移動 / つまずきと立て直し / 疲労歩行|
|sequence / turn_run|拾う、運ぶ、止まる / 止まる、振り向く、走る|
|quadruped / tripod|四脚の対角歩行 / 六脚の交互三脚歩行|

動物の解剖、荷重、筋活動、物体との衝突は再現していない。実機の制御には使わず、形状、関節可動域、時間、接触条件を接続先で再検査する。
