# Motion Forge · 関節編集の 2 例

1. `sit_rise.mp4` は座って立つ動作、`notice_turn.mp4` は気づいて振り向く動作。左から未編集の自作 B、最初の案、複数関節で分担した案。上から正面、側面、斜め。全列で同じ時刻、投影、縮尺の等速再生。頭の短線は前方軸。眼球の向きは記録していない。
2. 同名の BVH と JSON が右列の動作。60 fps、右手系、m、Y 上、正面 +Z。Blender のシーンを 60 fps にして BVH を読み込むか、[編集画面](https://josh-temple.github.io/motion-forge/studio.html) で JSON を開く。JSON は支持の計画と編集履歴を保持。回転をすでに適用しているので、同じ編集を重ねないよう注意。
3. `rotations.json` は各動作の自作 B に施した編集のリスト。各行は CLI の `--rotate` に渡す関節名、局所軸、角度、開始、頂点、終了。素材の 0 始まり。終了は含まず、その 1 つ前で追加角が 0° に戻る。画面上は 1 始まり。たとえば頂点 55 は 56 コマ目に相当する。
4. `checks.csv` では original が左、first が中央、edited が右。手首・膝の距離と、前腕・手と脚の線分間の距離は同側で計測。骨の線には厚みがなく、接触や安全性は判定できない。手足や目の表情、椅子や地面との実際の力は再現していない。

[着座を試す](https://josh-temple.github.io/motion-forge/studio.html#motion=sit_rise&pose=1&frame=147&view=side) · [振り向きを試す](https://josh-temple.github.io/motion-forge/studio.html#motion=notice_turn&pose=1&frame=56&view=oblique) · [実験手順と失敗例](https://github.com/Josh-Temple/motion-forge/blob/phase01/motion-research/research/POSTURE.md)

この ZIP のモーションは手続き生成した自作例。実測の原本、外部リグ、メッシュ、音声を含まない。既定の動作との比較用で、新たな利用許諾を付与するものではない。
