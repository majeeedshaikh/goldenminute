"""Marker tracking: full 6-DoF pose of the towel, in pure OpenCV.

This is what makes the baby rotate when the towel rotates. Without a marker
there is nothing to track -- a towel has no texture, so feature tracking has
nothing to hold on to. With one, every frame yields the marker's rotation and
translation relative to the camera, and anything drawn in marker coordinates
follows it.

Same technique AR Foundation uses for tracked images, and the same one Jafry
lectured on. It just runs here instead of in Unity, which means the AR lives in
the primary demo path rather than depending on a second device.

Camera intrinsics are ESTIMATED, not calibrated: fx = fy = image width,
principal point at the centre. That is a crude pinhole guess but it is accurate
enough for placement at this scale. Run tools_calibrate_camera.py with a
checkerboard if the model ever looks skewed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np

# MUST match the printed marker. Measure the black square with a ruler after
# printing -- 'fit to page' silently rescales and every distance derived from
# the pose is then wrong.
MARKER_MM = 100.0
DICT = cv2.aruco.DICT_4X4_50
MARKER_ID = 0


@dataclass
class Pose:
    rvec: np.ndarray          # Rodrigues rotation, camera <- marker
    tvec: np.ndarray          # translation in millimetres
    corners: np.ndarray       # 4x2 image points, clockwise from top-left
    marker_id: int

    @property
    def distance_mm(self) -> float:
        return float(np.linalg.norm(self.tvec))

    def rotation_matrix(self) -> np.ndarray:
        R, _ = cv2.Rodrigues(self.rvec)
        return R

    def as_dict(self) -> dict:
        """Wire format for the browser renderer. Millimetres throughout."""
        return {
            "found": True,
            "id": int(self.marker_id),
            "rvec": [float(v) for v in self.rvec.reshape(3)],
            "tvec": [float(v) for v in self.tvec.reshape(3)],
            "corners": [[float(x), float(y)] for x, y in self.corners],
            "distance_mm": round(self.distance_mm, 1),
        }


def intrinsics(width: int, height: int) -> Tuple[np.ndarray, np.ndarray]:
    f = float(width)
    K = np.array([[f, 0, width / 2.0],
                  [0, f, height / 2.0],
                  [0, 0, 1.0]], dtype=np.float64)
    return K, np.zeros((5, 1), dtype=np.float64)


class MarkerTracker:
    def __init__(self, marker_mm: float = MARKER_MM, dictionary: int = DICT):
        self.marker_mm = marker_mm
        d = cv2.aruco.getPredefinedDictionary(dictionary)
        params = cv2.aruco.DetectorParameters()
        # Sub-pixel corner refinement. Without it the pose jitters visibly and
        # a jittering baby reads as broken even when the tracking is fine.
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        self._detector = cv2.aruco.ArucoDetector(d, params)
        self._K = None
        self._dist = None
        self._last: Optional[Pose] = None
        self._misses = 0

        # Marker corner positions in its own coordinate frame, Z up, origin at
        # the centre. Order matches what detectMarkers returns.
        h = self.marker_mm / 2.0
        self._object_pts = np.array([
            [-h,  h, 0.0],
            [ h,  h, 0.0],
            [ h, -h, 0.0],
            [-h, -h, 0.0],
        ], dtype=np.float64)

    # ------------------------------------------------------------------
    def detect(self, frame_bgr, hold_frames: int = 8) -> Optional[Pose]:
        """Returns the pose, or the last known one for a few frames after the
        marker is briefly occluded -- hands pass over it constantly, and
        blinking the baby out every time would be unusable."""
        h, w = frame_bgr.shape[:2]
        if self._K is None:
            self._K, self._dist = intrinsics(w, h)

        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        corners, ids, _ = self._detector.detectMarkers(gray)

        if ids is None or len(ids) == 0:
            self._misses += 1
            return self._last if self._misses <= hold_frames else None

        idx = 0
        flat = ids.flatten()
        if MARKER_ID in flat:
            idx = int(np.where(flat == MARKER_ID)[0][0])

        img_pts = corners[idx].reshape(4, 2).astype(np.float64)
        ok, rvec, tvec = cv2.solvePnP(
            self._object_pts, img_pts, self._K, self._dist,
            flags=cv2.SOLVEPNP_IPPE_SQUARE)
        if not ok:
            self._misses += 1
            return self._last if self._misses <= hold_frames else None

        self._misses = 0
        self._last = Pose(rvec=rvec, tvec=tvec, corners=img_pts,
                          marker_id=int(flat[idx]))
        return self._last

    # ------------------------------------------------------------------
    def project(self, pose: Pose, points_mm: np.ndarray) -> np.ndarray:
        """Project points given in MARKER coordinates (mm, Z up) to the image."""
        pts, _ = cv2.projectPoints(
            np.asarray(points_mm, dtype=np.float64).reshape(-1, 3),
            pose.rvec, pose.tvec, self._K, self._dist)
        return pts.reshape(-1, 2)

    def draw_axes(self, frame, pose: Pose, length_mm: float = 60.0):
        cv2.drawFrameAxes(frame, self._K, self._dist, pose.rvec, pose.tvec,
                          length_mm, 3)
        cv2.polylines(frame, [pose.corners.astype(np.int32)], True,
                      (80, 220, 120), 2, cv2.LINE_AA)
        return frame

    @property
    def camera_matrix(self):
        return self._K
