#!/bin/bash
cd /tmp/claude-0/-home-user-my-profile-5/91c522c1-df78-5032-a093-2732fc126249/scratchpad/fruits
S="its mouth moving clearly in sync with the speech"; E="Static camera. High-quality 3D animated film."
[ -f ep2/s1.mp4 ] || python3 ltx_turbo.py fraise.png ep2/f1.wav ep2/s1.mp4 "The red strawberry character is furious and shouts at the camera, $S, eyebrows frowning hard, shaking its small fists. $E"
[ -f ep2/s2.mp4 ] || python3 ltx_turbo.py tomate.png ep2/t2.wav ep2/s2.mp4 "The red tomato character explains calmly with a smug, sly smile, $S, pointing forward with one small arm. $E"
[ -f ep2/s3.mp4 ] || python3 ltx_turbo.py fraise.png ep2/f3.wav ep2/s3.mp4 "The red strawberry character looks down at its own body in horror, eyes wide, then looks back up and stammers, $S. $E"
[ -f ep2/s4.mp4 ] || python3 ltx_turbo.py citron.png ep2/c4.wav ep2/s4.mp4 "The bored yellow lemon character delivers a dry sarcastic remark to the camera, $S, half-closed eyes, a slight smirk. $E"
[ -f ep2/s5.mp4 ] || python3 ltx_turbo.py fraise.png ep2/f5.wav ep2/s5.mp4 "The red strawberry character screams in outrage, mouth wide open, eyes huge, both small arms thrown up in the air. $E"
echo "fin du tour"
