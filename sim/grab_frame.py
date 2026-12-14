#!/usr/bin/env python3
"""抓一張 /camera/image_raw 存成 PNG：python3 sim/grab_frame.py out.png"""
import sys, zlib, struct
import numpy as np, rclpy
from rclpy.node import Node
from sensor_msgs.msg import Image

def save_png(path, rgb):
    h, w, _ = rgb.shape
    raw = b''.join(b'\x00' + rgb[i].tobytes() for i in range(h))
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    open(path, 'wb').write(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
                           + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))

def main():
    rclpy.init(); n = Node('grab_frame'); got = []
    n.create_subscription(Image, '/camera/image_raw', lambda m: got.append(m), 1)
    while not got: rclpy.spin_once(n, timeout_sec=1.0)
    m = got[-1]
    a = np.frombuffer(m.data, np.uint8).reshape(m.height, m.width, -1)[:, :, :3]
    if m.encoding.startswith('bgr'): a = a[:, :, ::-1]
    save_png(sys.argv[1], np.ascontiguousarray(a)); print(m.encoding, m.width, m.height, '->', sys.argv[1])
    rclpy.shutdown()

if __name__ == '__main__':
    main()
