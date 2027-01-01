# 収録物

このディレクトリの BVH は Motion Forge で曲線・歩順・関節拘束から手続き生成したもの。個別の実測系列、第三者のリグ・メッシュは含まない。すべて 60 Hz、長さ m、Y 上、+Z 正面、局所回転 ZXY。人型は末端を含めて 26 点。単体 10 本はファイル名の拡張子を除いた名前で再生成できる。[全 14 本の ZIP](https://josh-temple.github.io/motion-forge/downloads/motion-forge-assets.zip) には BVH、接地の計画と履歴を含む JSON、名前付きの末端ノードを加えた GLB を収録する。

```sh
motion-forge generate pickup -o pickup.json
motion-forge edit pickup.json --mirror --speed .9 -o take.bvh
```

接地計画が必要な場合は JSON を生成するか、編集画面の同梱素材から「JSONを保存」を選ぶ。後から BVH ファイルを開き直しても接地は復元できない。各クリップの最終サンプルは終端時刻を含む。再生成と往復検査は `python -m research.benchmark --assets`。四脚・六脚の簡略機構は `motion-forge generate quadruped` または `tripod` と `-o ファイル名.json` で生成する。物体、衝突、実機制御、力の計算は含まない。商用ライセンスをここで新たに付与しない。

[sequence.bvh](sequence.bvh) は追加の連続動作。単独動作の生成に加え [Python の合成例](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/examples/carry_sequence.py) を実行する。停止時にも拾った物を持ち続けるよう、1 秒から両手首間を +X 方向に 43.2 cm 保つ。物体そのものは含まない。

```sh
python examples/carry_sequence.py --video --output .local/sequence
```

[turn_run.bvh](turn_run.bvh) は [計画](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/examples/turn_run.plan.json) から作る 7.05 秒の連続動作。[quadruped.bvh](quadruped.bvh) は 15 点の四脚、[tripod.bvh](tripod.bvh) は 21 点の六脚。ともに 2.40 秒の簡略機構で、JSON の Tip に対応する BVH の足先は Hinge の End Site。

```sh
motion-forge compose --plan examples/turn_run.plan.json --audit .local/audit.json -o .local/turn_run.json
python -m research.showcase --video
```
