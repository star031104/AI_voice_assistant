@echo off
chcp 65001 >nul

cd /d E:\LLM\llama.cpp\build\bin\Release

set MODEL_DIR=E:\LLM\models\Qwen3-Reranker

llama-server.exe ^
 -m "%MODEL_DIR%\Qwen3-Reranker-4B-q4_k_m.gguf" ^
 --embedding ^
 --reranking ^
 --pooling rank ^
 --alias qwen3-reranker-4b ^
 -ngl auto ^
 -c 8192 ^
 -ub 8192 ^
 -t 10 ^
 --host 0.0.0.0 ^
 --port 8011

pause