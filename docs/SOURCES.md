# 取得目録とライセンス台帳

調査日 2026-12-31 UTC。対象は**データ**、コード、メッシュ、重みを分けて扱う。○ は出典が示す範囲で利用可、△ は制限・個別確認、× は標準許諾で不可、? は未確認（取得・利用を保留）。順序は **商用 / 改変 / 再配布**。立場の異なる第三者の権利まで保証しない。[独立レビュー](SOURCE_REVIEW.md) に固定版 URL、二次資料、重複 ID、条件の食い違いを記録した。リンク先を含む最新版の条件を利用前に再確認すること。

## 使用した資料と表示

**Carnegie Mellon University Graphics Lab Motion Capture Database**

> The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217.

- [本家](https://mocap.cs.cmu.edu/)の ASF/AMC を Bruce Hahne が MotionBuilder 向け BVH に変換（2010）。[una-dinosauria ミラーの利用条件 L169–183](https://github.com/una-dinosauria/cmu-mocap/blob/09a07f54f3bbb58797325f009282d0b2048a2871/READMEFIRST.txt#L169-L183)で商用・研究利用、変換の追加制約なしを確認。本家には直接接続できず。**○ / ○ / △**。原本の再配布や再許諾は行わない。CC0 とみなさない。論文の書誌連絡を希望する旨の記載あり。
- ミラー 2,548 BVH（2,181 固有 Git blob）。公称 120 Hz、今回 31 関節＋末端 7。歩走・跳躍・演技・日常作業。採用は [固定 73 窓](../src/motion_forge/data/study.csv)。T ポーズ除去、単位換算、初期方位・床補正、時間切出し、要約、投影・間引きした棒画動画に加工。[追加試験](../research/braking.csv) は別の 19 ファイルで先頭 T ポーズを除き、単位換算と集計のみを行った。原軌道は含めない。

**[100STYLE](https://www.ianxmason.com/100style/)** — Ian Mason, Sebastian Starke, Taku Komura (2022), [Real-Time Style Modelling of Human Locomotion via Feature-Wise Transformations and Local Motion Phases](https://doi.org/10.1145/3522618). [作者の宣言](https://github.com/ianxmason/local-phases/blob/f779488480182ba756db691c607893a8db558605/ReadMe.md#licensing)と [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) に従い **○ / ○ / ○**（クレジット、ライセンス、出典、改変表示、追加制限なし）。作者ページは直接接続不可。データと AI4Animation コード、Y Bot、他の変換版のモデルは別条件。

- 100 スタイル、歩走の前後左右・遷移等。[作者のカット表](https://github.com/ianxmason/local-phases/blob/f779488480182ba756db691c607893a8db558605/data-labelling/Unity/Assets/Data/Frame_Cuts.csv)の数値ペア 810 組、差分合計 4,055,978。作者 GitHub の [Swimming_FW.bvh](https://github.com/ianxmason/local-phases/blob/f779488480182ba756db691c607893a8db558605/data-labelling/Unity/Assets/Data/Swimming_FW.bvh) のみ動作確認。実ファイルは 23 関節＋末端 5、約 60 Hz。cm と仮定して m に変換、接地推定、往復誤差の集計を [別紙](../reports/100style.json) に保存。CMU の件数には加えない。全データや学習済みモデルは未取得。

## その他の指定起点

|資料・取得方法|規模 / FPS / 骨格 / 内容|商用 / 改変 / 再配布 と判断|
|---|---|---|
|[HOLD](https://github.com/rai-opensource/hold)・Git LFS 対象 BVH を選択|RAI Institute & Boston Dynamics、Vicon 276 原収録＋鏡像、4,053,854 フレーム、公称 120 Hz。歩走・横移動・椅子・箱。Z 上、足裏推定点、プロップ、G1 転写版。総関節数未確認|[CC BY 4.0](https://github.com/rai-opensource/hold/blob/main/LICENSE) **○ / ○ / ○**。表示条件は上記と同様。LFS 403、ポインターのみ。公称 576.6 分と単純計算 563.0 分の差は未解消。[80% 版は時間も変わる](https://github.com/rai-opensource/hold/blob/main/docs/process.md)|
|[gait-motion](https://github.com/na-bey/gait-motion)・コードから生成|27 関節、30 Hz、歩き 32、小走り 20、遷移 396 フレーム、BVH/CSV。実測ではない|コード [MIT](https://github.com/na-bey/gait-motion/blob/main/LICENSE) **○ / ○ / ○**。著作権・許諾表示保持。生成物は個別に確認。実装の転用なし|
|[Bandai Namco Research](https://github.com/BandaiNamcoResearchInc/Bandai-Namco-Research-Motiondataset)・GitHub ZIP|3 人、[1](https://github.com/BandaiNamcoResearchInc/Bandai-Namco-Research-Motiondataset/tree/master/dataset/Bandai-Namco-Research-Motiondataset-1) 日常・格闘・ダンス等 17×15 種、36,673 フレーム、[2](https://github.com/BandaiNamcoResearchInc/Bandai-Namco-Research-Motiondataset/tree/master/dataset/Bandai-Namco-Research-Motiondataset-2) 移動・手等 10×7 種、384,931 フレーム。ともに 30 Hz、BVH 22 関節は二次情報|データ CC BY-NC 4.0 **× / △ / △**。非商用、表示・変更明示。商用は別途相談。Blender ツールは MIT|
|[AMASS](https://amass.is.tue.mpg.de/)・アカウントと規約確認後に個別取得|論文時点 15 データセット、300 人超、11,000 動作超・40 h 超、FPS は元収録別。SMPL+H、DMPL、SMPL-X、日常・スポーツ等|[作者の利用条件](https://github.com/nghorbani/amass/blob/master/LICENSE.txt) **× / △ / ×**。非商用の研究・教育・芸術、単一利用者。改変条項と追加許諾、人体モデルの別契約も要確認。商用学習不可。同意・取得なし|
|[LAFAN1](https://github.com/ubisoft/ubisoft-laforge-animation-dataset)・Git LFS ZIP|5 人、77 系列、496,672 フレーム、30 Hz。22 関節 BVH（二次）、障害物・歩走・戦闘・ダンスなど|CC BY-NC-ND 4.0 **× / △ / △**。非商用の私的改変と改変物共有を区別。共有は非商用の未改変物に表示を付す。比較動画の対象外|
|[BONES-SEED](https://huggingface.co/datasets/bones-studio/seed)・条件確認後 HF で申請|[二次資料](https://github.com/NVlabs/GR00T-WholeBodyControl/blob/main/docs/source/user_guide/training_data.md) 522 人、71,132 原本＋71,088 鏡像、約 288 h、120 Hz、8 分類、SOMA Uniform/Proportional BVH・G1 CSV|**? / ? / △**。[契約本文](https://bones.studio/info/seed-license)は直接未確認。同意・資格・再配布の制限ありとされるため取得なし。[viewer](https://github.com/bones-studio/seed-viewer) の Apache 2.0 をデータに適用しない|
|[DeepFly3D](https://github.com/NeLy-EPFL/DeepFly3D)・コードとサンプルへの案内|係留ハエの多視点 2D→3D 推定、例 7 カメラ×15 時刻×38 点。入出力 FPS は設定依存。固定本数のモーション集ではない|データ・重み **? / ? / ?**。コード LICENSE は LGPLv3、README は GPLv3 表示で不一致。組み込み保留|
|[Handcraft](https://github.com/kevintngo/handcraft)・GLB、Blender、Unreal|64 動作×左右、60 Hz、片側 16 骨。指・手首・物体の持ち替え、マスクとイベント。実測かは未確定|リポジトリ MIT **○ / ○ / ○**、著作権表示と許諾文、Three.js NOTICE を維持。外部エンジン等は別条件|

## 追加の研究・OSS、適用先

|対象|調査結果・判断|今回の設計または次の検証|
|---|---|---|
|[MANN Dog, Starke et al. 2018](https://github.com/sebastianstarke/AI4Animation/tree/master/AI4Animation/SIGGRAPH_2018)|犬の歩・速歩・駈歩・休止。二次情報 51 BVH 約30分 60 Hz 21関節。データ CC BY-NC 4.0 **× / △ / △**、コード別条件|4 脚接地順の候補。四脚作例は自作|
|[RGBD-Dog, CVPR 2020](https://github.com/CAMERA-Bath/RGBD-Dog)|犬 5 頭、5 種、RGB 59.97 Hz、Kinect 約6 Hz、BVH、マーカー。教員による学術申請が必要、**△ / ? / ?**|先頭中立姿勢の分離、複数周波数同期。申請なし|
|[FlyGym / NeuroMechFly v2](https://github.com/NeLy-EPFL/flygym)|ハエの身体・感覚シミュレータ、刻み幅依存。コード Apache 2.0 **○ / ○ / ○**、表示・変更・NOTICE 条件|脚ごとの位相や接地を検査。合成と実測を分離|
|[MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie)|ヒューマノイド・四脚・腕の MJCF モデル。収録 FPS なし。モデルごとの LICENSE **△ / △ / △**|実機前にモデル軸と可動域の照合が必要。制御出力は対象外|
|[Motion Matching](https://github.com/orangeduck/Motion-Matching)|コード MIT **○ / ○ / ○**、同梱 LAFAN1 系データは別条件|姿勢・軌道距離で接続候補を探す拡張。今期は明示的な時間重複と SLERP|
|[Harvey et al., Robust Motion In-betweening 2020](https://github.com/ubisoft/ubisoft-laforge-animation-dataset) / [Kobayashi et al. 2023](https://arxiv.org/abs/2306.08861)|公式リポジトリと書誌から課題・評価単位を確認。論文の本文や図は未転載|補間区間とスタイルの比較を分離。同時収録や演者を跨ぐリークに注意|
|[HuMBLE](https://arxiv.org/abs/2610.10489) / [HOLD 処理記録](https://github.com/rai-opensource/hold/blob/main/docs/process.md)|処理記録で足裏推定、箱の寸法推定、縮尺と時間の関係を確認。論文本文未確認|足先一点から足裏全体の識別へ発展させる。推定点をセンサー実測と呼ばない|

資料の横断照合には [Shi の目録](https://github.com/Shimingyi/awesome-animation-datasets) と [DTMR](https://github.com/nicolejrkim/DTMR) も参照。上記は出典の記述と本プロジェクトの採用判断であり法的助言ではない。公開リポジトリにあることだけでは利用許諾としない。

## 骨格の互換性検査に用いた追加資料

モデルの定義だけを使用した。運動系列は Motion Forge で作成した。モデルの XML、メッシュ、変換した関節列を同梱しない。

|対象・取得方法|規模・単位・内容|商用 / 改変 / 再配布 と条件|
|---|---|---|
|[Unitree G1](https://github.com/google-deepmind/mujoco_menagerie/tree/75baad4273c9baa79bbafd158a96098831a96b3a/unitree_g1) の g1.xml|人型 30 リンク＋浮遊根の自由度と 29 回転軸、m。足裏球 8 点。固定 FPS なし|Unitree Robotics [BSD-3-Clause](https://github.com/google-deepmind/mujoco_menagerie/blob/75baad4273c9baa79bbafd158a96098831a96b3a/unitree_g1/LICENSE) **○ / ○ / ○**、表示・免責文・推奨への名称利用禁止を維持|
|[Unitree Go2](https://github.com/google-deepmind/mujoco_menagerie/tree/75baad4273c9baa79bbafd158a96098831a96b3a/unitree_go2) の go2.xml|四脚 13 リンク＋浮遊根の自由度と 12 回転軸、m。足球 4 点。固定 FPS なし|Unitree Robotics [BSD-3-Clause](https://github.com/google-deepmind/mujoco_menagerie/blob/75baad4273c9baa79bbafd158a96098831a96b3a/unitree_go2/LICENSE) **○ / ○ / ○**、上記と同じ。著作権表示は個別に異なる|
|[Vaxenburg et al., Nature 2025, FlyBody](https://doi.org/10.1038/s41586-025-09029-4) の [fruitfly.xml](https://github.com/TuragaLab/flybody/blob/d015e9bfe441bd90ae431bac24c55cb74bdbce26/flybody/fruitfly/assets/fruitfly.xml)|ショウジョウバエ 67 リンク、102 回転軸、うち脚 66、浮遊根。固定 FPS なし。[cm 系の単位](https://github.com/TuragaLab/flybody/blob/d015e9bfe441bd90ae431bac24c55cb74bdbce26/flybody/tasks/constants.py#L12-L21)。筋・映像・行動データは使っていない|本体 [Apache-2.0](https://github.com/TuragaLab/flybody/blob/d015e9bfe441bd90ae431bac24c55cb74bdbce26/LICENSE) **○ / ○ / ○**。ライセンス・著作権等の表示、変更表示、該当 NOTICE などを維持。リンク先の追加データには適用を仮定しない|

関連する [FlyGym の抽出記録](https://github.com/NeLy-EPFL/flygym/blob/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc/src/flygym_demo/complex_terrain/assets/single_steps_flybody.meta.json) は前・中・後脚を 200 位相に標本化し、各脚の 7 自由度を記載。シミュレーションの時間刻み、周期の標本数、ビデオの撮影 FPS を区別する。今回の FlyBody 試験ではこの軌道を利用しない。

## 六脚の追加試験

[NeLy, EPFL, FlyGym](https://github.com/NeLy-EPFL/flygym/tree/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc) の [Spotlight 歩行例](https://github.com/NeLy-EPFL/flygym/blob/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc/src/flygym_demo/spotlight_data/assets/spotlight_behavior_clip.npz)。作者が歩行の実験記録として [再生例](https://github.com/NeLy-EPFL/flygym/blob/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc/scripts/replay_behavior_cpu.py#L1-L10) と [配列の説明](https://github.com/NeLy-EPFL/flygym/blob/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc/src/flygym_demo/spotlight_data/preprocessing.py#L10-L49) を提供。固定版の GitHub から申請不要で取得した同梱の 1 試行、330 Hz、660 標本、脚ごとに 5 点と 7 自由度。clip 内の点の予測と再構成の前後成分から、相対時差の要約だけを取得した。[計測法](../research/GAIT.md) と [版の照合](../research/spotlight.py) を参照。

[パッケージと同梱指定](https://github.com/NeLy-EPFL/flygym/blob/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc/pyproject.toml#L137-L149) は [Apache-2.0](https://github.com/NeLy-EPFL/flygym/blob/a63dc91a7ce432452e6521c2f3dcc1a7c2c7c6bc/LICENSE) **○ / ○ / ○**、再配布する場合はライセンス、権利表示、変更明示、該当する NOTICE 等を維持。別に配布される収録全体の条件は **? / ? / ?**。今回は同梱例の分析に限定し、原配列・軌道・実測動画は配布しない。FlyBody の骨格試験と別の実験。

## 四脚データの追加確認（軌道未取得）

|資料・入手先|規模・FPS・骨格・動き|判断|
|---|---|---|
|[Peng et al., RSS 2020, motion_imitation](https://github.com/erwincoumans/motion_imitation/tree/d0e7b963c5a301984352d25a3ee0820266fa4218/retarget_motion/data)|犬の 15 組の位置・姿勢のテキスト、歩走・旋回。[元名と切出し](https://github.com/erwincoumans/motion_imitation/blob/d0e7b963c5a301984352d25a3ee0820266fa4218/retarget_motion/data/dog_clips_info.txt)。転写の刻みは .01667 秒、関節総数は未照合|ルートの Apache-2.0 と [データの CC BY-NC 4.0](https://github.com/erwincoumans/motion_imitation/blob/d0e7b963c5a301984352d25a3ee0820266fa4218/retarget_motion/data/LICENSE.txt) を区別。データ **× / △ / △**。AI4Animation と独立の収録とは数えない|
|[INSIGNEO / Mouse-Gait-OpenSim-Pipeline](https://github.com/INSIGNEO/Mouse-Gait-OpenSim-Pipeline/tree/e0d852ceb35144162877d73a928f33ad8f859e80)|Vicon マウス後肢の速歩例 10 C3D。[処理設定](https://github.com/INSIGNEO/Mouse-Gait-OpenSim-Pipeline/blob/e0d852ceb35144162877d73a928f33ad8f859e80/src/c3d_to_trc.m#L10-L11) は軌道 120 Hz、床反力 960 Hz。実ファイル未検査|コード MIT。データは [導入確認のみ](https://github.com/INSIGNEO/Mouse-Gait-OpenSim-Pipeline/blob/e0d852ceb35144162877d73a928f33ad8f859e80/src/22weeks/Cage51L/Vicon_data/README.md) を明記し研究解析に不適。条件 **△ / ? / ?**。利用しない|
|[Valerio / SPM-mouse-gait](https://github.com/valeriothomas/SPM-mouse-gait/tree/543ffddda55fba3beb94fe96a95efde50567a0a1)|後肢マーカーの歩行 18 C3D。[スクリプト](https://github.com/valeriothomas/SPM-mouse-gait/blob/543ffddda55fba3beb94fe96a95efde50567a0a1/src/Process_marker_data.py#L55) の設定は 200 Hz。関節数未照合|コード MIT。[デモ用例](https://github.com/valeriothomas/SPM-mouse-gait/blob/543ffddda55fba3beb94fe96a95efde50567a0a1/src/c3d_files/README.md) への明示許諾は不確実なためデータ **? / ? / ?** として保留。同著者の別プロジェクトの制限を一律に適用しない|

## マーカーと床反力の独立した記録

Marcos Duarte, Renato Naville Watanabe (2026). [Notes on Scientific Computing for Biomechanics and Motor Control](https://doi.org/10.5281/zenodo.23654869) (v0.2.0)。使用したファイルは [BMClab/BMC の Git 固定版](https://github.com/BMClab/BMC/tree/2706e1bac4f6c01c3081a751c6422ed4d061feb0/data)。[作者の宣言](https://github.com/BMClab/BMC/blob/2706e1bac4f6c01c3081a751c6422ed4d061feb0/README.md#license) に従い非ソフトウェア資料は [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)、**商用 ○ / 改変 ○ / 再配布 ○**。著者・出典・ライセンス・変更点の表示、追加制限なし。コードは MIT。上記 DOI は作者が提示する文献表記で、試験では Git の版とファイルを特定した。

- 2027-01-01 UTC に [作者の 2 試行の解説](https://github.com/BMClab/BMC/blob/2706e1bac4f6c01c3081a751c6422ed4d061feb0/notebooks/read_trc_forces_files.py#L29-L35) と [単位](https://github.com/BMClab/BMC/blob/2706e1bac4f6c01c3081a751c6422ed4d061feb0/notebooks/read_mac_ascii_files.py#L715) を確認。申請不要の公開ファイル walk1、walk2 の TRC と .forces、計 4 ファイル。歩行、28 点の位置 150 Hz（364 / 251 標本）、7 枚の床反力計の出力 450 Hz（1,092 / 753 標本）。関節回転と骨階層はない。マーカーの単位換算、床反力の閾値化、足の対応と支持区間の比較を [別実験](../research/PLATES.md) に使用する。入力の時系列、被験者情報や原ファイルは収録しない。
- [OpenSim Core の Moco 例](https://github.com/opensim-org/opensim-core/blob/7e60ab548bd77562a78d1fdac1447a7bec64c17f/OpenSim/Examples/Moco/example3DWalking/README.txt) と [API の NOTICE](https://github.com/opensim-org/opensim-core/blob/7e60ab548bd77562a78d1fdac1447a7bec64c17f/NOTICE) も照合。API は Apache-2.0。歩行例では他のモデル配布元への言及があり、個別データの条件は **? / ? / ?**、実測本体は取得せず。
