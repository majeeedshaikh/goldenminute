#!/bin/bash
# Walk back through mediapipe releases to find the newest one that still ships
# the legacy Solutions API (mp.solutions.hands) AND imports cleanly on macOS
# arm64. 0.10.35 has already removed it; 1.0.x aborts in the Metal layer.
#
#   bash tests/find_mediapipe.sh
#
# Run inside the activated .venv312.

CANDIDATES="0.10.31 0.10.26 0.10.21 0.10.18 0.10.14 0.10.11 0.10.9"

for V in $CANDIDATES; do
  printf "trying mediapipe==%s ... " "$V"
  if ! uv pip install "mediapipe==$V" --quiet >/dev/null 2>&1; then
    echo "no wheel for this python/platform"
    continue
  fi
  RESULT=$(python -c "
import sys
try:
    import mediapipe as mp
    has = hasattr(mp, 'solutions') and hasattr(mp.solutions, 'hands')
    print('HAS_SOLUTIONS' if has else 'no solutions attr')
except Exception as e:
    print(f'import failed: {type(e).__name__}: {e}')
" 2>&1 | tail -1)

  if [ "$RESULT" = "HAS_SOLUTIONS" ]; then
    # Also confirm it can actually construct the graph without aborting --
    # that is a separate failure mode from the attribute simply existing.
    printf "solutions present, testing graph construction ... "
    if python -c "
import mediapipe as mp, numpy as np
h = mp.solutions.hands.Hands(static_image_mode=False, max_num_hands=2,
                             model_complexity=0,
                             min_detection_confidence=0.6,
                             min_tracking_confidence=0.5)
img = np.zeros((480,640,3), dtype=np.uint8)
h.process(img); h.close()
print('GRAPH_OK')
" >/dev/null 2>&1; then
      echo "WORKS"
      echo
      echo "======================================================"
      echo "  USE THIS:  mediapipe==$V"
      echo "======================================================"
      exit 0
    else
      echo "graph aborted"
    fi
  else
    echo "$RESULT"
  fi
done

echo
echo "No mediapipe release worked. Tell Claude - the fallback is running the"
echo "hand_landmarker TFLite model directly via tflite-runtime, bypassing"
echo "MediaPipe's graph layer entirely (that layer is what keeps crashing)."
exit 1
