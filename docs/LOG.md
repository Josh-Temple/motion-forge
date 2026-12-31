# Phase 01 作業記録・再開地点

日付はクラウドの UTC。コミットごとに再開可能な単位に分ける。

## 2026-12-31 / 01 調査と設計
- origin/main の c864a17（README のみ）から phase01/motion-research を作成。Python 3.12、NumPy/SciPy、FFmpeg 7.1、Blender 4.3.2、Chromium を確認。
- GitHub の README、ライセンス、ツリーを確認。HOLD は CC BY 4.0、Git LFS の取得は 403。ポインターをデータとして扱わない。AMASS は同意が必要なため取得しない。CMU の Hahne BVH 版は同梱 READMEFIRST の利用条件を確認。比較には変換・可視化した抜粋だけを使う。
- 候補は CMU 10 群。異なるファイルを単位にし、同一演者の反復を独立標本とみなさない。主観的な気づきや疲労は、向きの変化や演技ラベルで代用できる範囲だけ扱う。
- 次は共通形式と BVH 往復、運動学、実測の抽出、独立した手続き生成、比較と修正、連携・レビュー。原本は /workspace/scratch/mf/ 以下に分離。
