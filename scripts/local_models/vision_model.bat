@echo off
chcp 65001 >nul

cd /d E:\LLM\llama.cpp\build\bin\Release

set MODEL_DIR=E:\LLM\models\Qwen3-VL

llama-server.exe ^
 -m "%MODEL_DIR%\Qwen3VL-2B-Instruct-Q4_K_M.gguf" ^
 --jinja ^
 --mmproj "%MODEL_DIR%\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf" ^
 -ngl auto ^
 -c 8192 ^
 -t 10 ^
 --host 0.0.0.0 ^
 --port 8001

pause