@echo off
chcp 65001 >nul

cd /d E:\LLM\llama.cpp\build\bin\Release

set MODEL_DIR=E:\LLM\models\Qwen3.5

llama-server.exe ^
 -m "%MODEL_DIR%\Qwen3.5-9B-Uncensored-HauhauCS-Aggressive-Q4_K_M.gguf" ^
 --jinja ^
 --chat-template-kwargs "{\"enable_thinking\":false}" ^
 -ngl auto ^
 -c 8192 ^
 -t 10 ^
 --host 0.0.0.0 ^
 --port 8000

pause