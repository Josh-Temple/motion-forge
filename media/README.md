# 等速比較 MP4

列は左から実測加工、A（粗いキーポーズ補間）、B（修正した手続き生成）。行は上から正面、側面、斜め 45 度。頭の棒は頭部の向きで視線ではない。時間・カメラ・縮尺を各動画内で共有。モデルの寸法は異なる。音声なし。

The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.

CMU Graphics Lab 収録、Bruce Hahne による BVH 変換、[固定ミラー](https://github.com/una-dinosauria/cmu-mocap/tree/09a07f54f3bbb58797325f009282d0b2048a2871)。左列は [選定表](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/src/motion_forge/data/study.csv) の reference を切出し、初期方位・床補正・投影・30 fps 間引きして描画したもの。条件と変更点は[台帳](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/docs/SOURCES.md)参照。

追加の [sequence.mp4](sequence.mp4) は自作のみ。左は同じタイミングの単純補間、右は足と手を調整した連続動作。3 視点の並びは上記と同じ。比較元の外部素材は用いていない。

[elbows.mp4](elbows.mp4) も自作のみ。走行停止の B、肘の曲げを変えた案、さらに 0.10 秒遅らせた案の順。[追加検査](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/research/BRAKING.md) を参照。

[joins.mp4](joins.mp4) は接続時に後続の冒頭を残す場合と短縮する場合の比較。2 秒ごとに動作が切り替わる。[接続検査](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/research/TRANSITIONS.md) を参照。

[tripod.mp4](tripod.mp4) は自作の六脚機構の脚の順序と支持時間の比較。上の 3 視点と真上。実際の昆虫の映像や関節位置を含まない。[位相の調査](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/research/GAIT.md) を参照。

[swing.mp4](swing.mp4) は遊脚の補正について、走行・跳躍・立て直しを各 40 コマで比較。左が自作 B、右が補正案。この追加例は 60 fps。[追試結果](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/research/SWING.md) を参照。

[turn_run.mp4](turn_run.mp4) は [同じ制作指示](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/examples/turn_run.plan.json) からの自作 2 案。振り向きから走行減速へ移る 4.75〜6.75 秒を 60 fps の同じ時刻で比較した。左は 0.30 秒の位置補間、右は 0.60 秒の水平速度補間と踵の調整。[判定条件と失敗例](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/research/SEQUENCES.md) を参照。

`posture_sit_rise.mp4` と `posture_notice_turn.mp4` は [局所回転の追加実験](https://github.com/Josh-Temple/motion-forge/blob/5d1cb87b572d2c964c376ea26ac26a5e71f4fa56/research/POSTURE.md)。自作 B、最初の案、分担後の案を同時刻で比較。60 fps。公開サイトでは [関節編集の ZIP](https://josh-temple.github.io/motion-forge/downloads/motion-forge-posture.zip) に同梱。
