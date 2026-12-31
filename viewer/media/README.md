# 等速比較 MP4

列は左から実測加工、A（粗いキーポーズ補間）、B（修正した手続き生成）。行は上から正面、側面、斜め 45 度。頭の棒は頭部の向きで視線ではない。時間・カメラ・縮尺を各動画内で共有。モデルの寸法は異なる。音声なし。

The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.

CMU Graphics Lab 収録、Bruce Hahne による BVH 変換、[固定ミラー](https://github.com/una-dinosauria/cmu-mocap/tree/09a07f54f3bbb58797325f009282d0b2048a2871)。左列は [選定表](../../src/motion_forge/data/study.csv) の reference を切出し、初期方位・床補正・投影・30 fps 間引きして描画したもの。条件と変更点は[台帳](../../docs/SOURCES.md)参照。

追加の [sequence.mp4](sequence.mp4) は自作のみ。左は同じタイミングの単純補間、右は足と手を調整した連続動作。3 視点の並びは上記と同じ。比較元の外部素材は用いていない。

[elbows.mp4](elbows.mp4) も自作のみ。走行停止の B、肘の曲げを変えた案、さらに 0.10 秒遅らせた案の順。[追加検査](../../research/BRAKING.md) を参照。
