# 収録物

このディレクトリの BVH は Motion Forge で曲線・歩順・関節拘束から手続き生成したもの。個別の実測系列、第三者のリグ・メッシュは含まない。既定の `generate` は 60 Hz、長さ m、Y 上、+Z 正面、26 点（末端含む）、局所回転 ZXY。単体 10 本はファイル名の拡張子を除いた名前で再生成できる。合成例 sequence は後述のスクリプトで作る。

```sh
motion-forge generate pickup -o pickup.json
motion-forge edit pickup.json --mirror --speed .9 -o take.bvh
```

BVH に書かれない ToeBase 接地・履歴は JSON を生成して利用する。各クリップの最終サンプルは終端時刻を含む。再生成と往復検査は `python -m research.benchmark --assets`。四脚・六脚の簡略機構は `motion-forge generate quadruped` または `tripod` と `-o ファイル名.json` で生成する。物体、衝突、実機制御、力の計算は含まない。商用ライセンスをここで新たに付与しない。

[sequence.bvh](sequence.bvh) は追加の連続動作。単独動作の生成に加え [Python の合成例](https://github.com/Josh-Temple/motion-forge/blob/82e5e3a37d65677aa3bbdc4765b78725f91aa44b/examples/carry_sequence.py) を実行する。停止時にも拾った物を持ち続けるよう、1 秒から両手首間を +X 方向に 43.2 cm 保つ。物体そのものは含まない。

```sh
python examples/carry_sequence.py --video --output .local/sequence
```
