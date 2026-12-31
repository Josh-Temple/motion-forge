# Phase 01 コア独立レビュー

2026-12-31 UTC、レビュー用AIによるコード精査と再現試験。対象は初期 HEAD 1773356a2595cb7e30b3a5d9b797b275338a5b7a の `src/motion_forge/{model,bvh,rotation,kinematics,rigging,timeline,metrics,authoring,render}.py` と対応テスト。担当者が作業中に直した差分を 03:09 UTC の作業ツリーで追試した。レビュー側によるリポジトリ変更・ネットワークアクセスなし。独立した人による動作認知試験ではない。

## 再現された不具合と追試

|優先度|問題と再現条件|修正案・追試|
|---|---|---|
|高|model.Clip.to_dict() が座標契約 SPACE を直参照。v=c.to_dict() の後 v['space']['up']='+Z' とすると、後続の全クリップで up・forward が共に +Z、Clip.from_dict(v) の誤通過を確認。|座標辞書をコピーする。修正後は不正値を拒否し、他クリップの上方向は +Y。|
|高|model.Clip.edited 経由の aim 結果について d.translations[:,0,0]+=7 で入力 c の X も7m移動した。接地配列・sources も同一参照。元データ、実験比較、権利情報を壊しうる。|配列とメタデータ、出典、リグを独立させる。修正後に配列と出典の同一参照なし。回帰テストで入れ子辞書まで確認。|
|高|kinematics.plant の先端が End Site のとき、無条件の tip_world で ValueError。root→knee→end、長さ0.6mずつ、root高1m、7枚でZ方向1cm/枚移動、全枚end接地。|End Site には先端回転を与えない。修正後は平均滑り4.2e−15 m/s、侵入と浮きの最大値は各1.7e−16 m。|
|中|rigging.retarget で End Site を対応指定すると例外、指定を外すと同じリグでも先端の接地が消失。|接地転送を回転転送と分ける。修正後は end を含む恒等対応で全接地を維持。呼出側で対応を明示する必要は残る。|
|高|metrics.human_features(generate('jump_land')) の unsupported_longest_s は0.45秒。接地を除去したBVH相当の同じ動作では0.0秒を誤報。|注釈がない場合は None。修正後に確認済み。|
|中|render.timed_board([generate('jump_land')],fps=60) で180枚。video の既定引数30により3秒が6秒になる。|Board に FPS を保存し、video も同じ値を使用する。修正後の Board は60 fps。FFmpeg呼出の修正はコードで確認。このレビューでは動画書き出し未実行。|
|中|authoring.Score.pose の sit_rise で Hand__end と同側 UpLeg→Leg 線分の最短距離1.66cm。60 fps、0始まりframe 86。左右とも79–124の46枚で5cm未満。膝近くの大腿軸の下に指先が達し、肉付け後の貫通リスク。|座位の手IKに tip_world=orientation(0, -90) を追加。インメモリ検証と修正後の実装で最小6.89cm、局所角ステップ最大4.341°は不変。距離は線分ベースでメッシュ衝突の実測値ではない。|
|中|bvh.loads(dumps(Clip.still(rig))) で rig=Rig(['root','foo','tip','foo__end'],[-1,0,1,0],np.ones((4,3)),ends=('tip',)) を復元できない。仮の終端名が後ろの関節名と衝突する。|全関節名を確定してから終端の仮名を採番。修正後は foo__end_ と foo__end が共存。|
|中|timeline.blend で等価な基準回転 q と −q を持つ2リグを非互換として拒絶。|各関節で min(‖q−r‖,‖q+r‖) を比較。修正後は合成成功。|

## 想定範囲に関する留意点

- **床接地の専用マスク**。quality と human_features はすべての contacts を床支持とみなす。跳躍中に保持物との接触を意図した LeftHand=True を全フレームに加えると、非支持0秒、浮き2.20mになる。床以外の接触情報は別記録にするか、支点を明示選択できるAPIが必要。非支持は前後とも接地が確認できた区間だけを報告する仕様を明記し、端で切れた飛翔をゼロと読み違えないこと。
- **標本化**。60 fps の walk_stop を retime(fps=24) すると平均滑り約0.000313 m/s、最大浮き0.08mm。別レートへの再サンプリングは接地固定の保証を維持しない。1 fps の carry では遊脚を取りこぼし、異なる接地区間の点が隣接して平均滑り0.868 m/s。元の高FPSで計測し、出力側でも検査する。12/24/30/60/120/240 fps の全10種の生成で予定支点の浮き・滑りは試験許容値内。再現に用いるFPSを記録する。
- **比較の解釈**。block はIK済みのピン留め元を約5Hzでキーポーズ化して補間。pin との差は密な制御と疎な局所補間を同時に含む。pin と final にも複数の同時変更がある。接地補正器単独の因果効果や普遍的な自然さまでは主張しない。実測推定マスク、計画マスク、可視印象を分ける。
- **出典**。authoring ではファイル参照や実測原本の直接再生を認めない。BVH には sources / contacts が載らないので、外部素材利用時は JSON あるいは台帳を必ず併存。別途の資料・利用条件レビュー参照。

## 検証範囲

`PYTHONDONTWRITEBYTECODE=1 python -B -m pytest -p no:cacheprovider -q tests/test_authoring.py tests/test_motion.py tests/test_metrics.py tests/test_format.py -k 'not json_schema_and_metadata'` の再実行で **63 passed、1 deselected**。書き込みを伴う一時ファイルテストは読み取り専用要件により対象外。AnyIOプラグイン由来のpytest非推奨警告1件。CLI、実測研究用スクリプト、HTML、Blender、権利の法的判断は今回の対象外。
