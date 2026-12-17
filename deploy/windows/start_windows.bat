@echo off
rem 内線ナビを Windows で起動します（Python 3.10 以上をインストール済みであること）
rem 初回のみ: python -m pip install -r requirements.txt
rem タスクスケジューラに「コンピューターの起動時」で登録すると常駐できます（docs\deployment.md 参照）
cd /d "%~dp0\..\.."
rem データの保存先を変える場合（例）
rem set NAISEN_DATA_DIR=D:\naisennavi-data
python manage.py run --host 0.0.0.0 --port 8088
