# 共通形式 motion-forge/1

交換用 JSON の構造は [JSON Schema](clip.schema.json)、値と次元の相互検証は `Clip.from_dict` と `Rig` を使う。既知の最上位キーと rig の全項目を必須とし、拡張項目は meta に置く。編集結果は元クリップと配列・メタデータを共有しない。独自の処理を加える場合も、コピーした配列と `clip.edited` を使う。

| フィールド | 意味 |
|---|---|
| version, space | 右手系、Y 上、基準正面 +Z、m、ベクトルを回す能動回転、四元数 xyzw。正面を向く人体では +X が本人の左 |
| rig.names, parents | J 個の固有名と親 index。唯一の根は先頭 -1、以降は子より先に親。多根は仮想根を付ける |
| rig.offsets, rest | 親座標での基準位置 J×3、基準局所回転 J×4。ゼロ長の補助関節も可 |
| rig.ends | BVH End Site に相当する追跡専用末端。独自チャンネルを持たない |
| fps | 等間隔。フレーム i の時刻は i/fps 秒。最後のサンプルの時刻と全画像の表示時間は 1/fps 異なる |
| translations, local | F×J×3、F×J×4。基準からの平行移動差分と回転。ルート移動も index 0 で表す |
| contacts | 関節名ごとに F 個の真偽値。床に対する点の支持だけを表す。物体把持・椅子等の接触は混ぜず別途 meta で管理する。キーがなければ不明。測定か推定か設計かは meta に記録 |
| sources | 由来を示す id 必須のオブジェクト列。実測の引き渡しでは版、URI、ライセンス、切出し、変換条件も残す。空列は由来未登録であり公開許諾を意味しない |
| meta | 任意の JSON object。history で編集を追跡。元のチャンネル等は来歴であり編集後の姿勢を定義しない |

各時刻の順運動学は `Qj = Qparent * rest[j] * local[j]`、`Pj = Pparent + rotate(Qparent, offsets[j] + translations[j])`。根の親は原点、単位回転。連続補間では q と −q の同一性に注意。将来の可変時刻列や複数 actor は別バージョンを定義する。

## 入出力の選択

|形式|向く作業|落ちる情報・注意|Phase 01|
|---|---|---|---|
|JSON|制作履歴、マスク、基準姿勢とアニメーションの分離|冗長。メッシュ、物理形状、トルクは持たない|正本、読み書き可|
|BVH|人・動物の階層とサンプルを交換|軸と単位が自己記述されない。回転順・特異点・余分な T ポーズ。接地と出典を別保管|直接読み書き。Euler は宣言順の内因性回転。非根平行移動と混在順にも対応|
|glTF 2.0 / GLB|m・Y 上、回転 xyzw、スキン、ブラウザ配信、複数トラック|逆バインド行列と基準姿勢の区別、補間の違い。接地には追加仕様が必要|Blender 経由の書出し例。直接入出力なし|
|FBX|DCC 間のリグ・アクション・メッシュ|単位、pre/post rotation、ボーン軸、実装差、SDK 条件|直接実装なし。Blender 側で変換後に FK を再検査する|

BVH の `scale` は **1 ファイル単位あたりの m**、`basis` は直交行列。列ベクトルで `forge = scale * basis @ file`。出力も同じ引数で逆変換する。既定は m、恒等。回転は鏡映時に軸ベクトルの符号も変換する。1 標本 1 行、UTF-8、固有名、単一 ROOT、各軸・各種チャンネルは 1 回まで。読み込み時に End Site 名を親から合成。出力は深さ優先、基準回転を各時刻に焼き込み、必要な XYZ 平行移動と 3 回転に再構成する。元の Euler 数値、360 度を超えるフレーム間回転、チャンネル順、末端名、関節配列順は保証しない。FK は名前と親を対応させ比較する。

CLI の `edit --crop START STOP` は元標本を 0 始まりの半開区間 [START, STOP) で切り、速度や FPS 変更をその後に適用する。研究用の選定表の last は両端含みのため STOP は last + 1。

参考 [BVH 解説](https://research.cs.wisc.edu/graphics/Courses/cs-838-1999/Jeff/BVH.html) / [glTF 2.0](https://github.com/KhronosGroup/glTF/blob/main/specification/2.0/Specification.adoc) / [Blender BVH](https://docs.blender.org/manual/en/latest/addons/import_export/anim_bvh.html)。
