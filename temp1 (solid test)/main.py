import sys
from PyQt6.QtWidgets import QApplication

# 假设你的主窗口类写在 gui 文件夹下的 main_window.py 中
from gui.main_window import MainWindow

def main():
    # 1. 创建 QApplication 实例，sys.argv 允许程序接收命令行参数
    app = QApplication(sys.argv)
    
    # 全局样式设置（可选，例如设置为统一的深色主题或字体）
    app.setStyle("Fusion") 

    # 2. 创建主窗口实例
    window = MainWindow()
    
    # 3. 显示主窗口
    window.show()

    # 4. 进入应用程序的主循环，等待用户交互
    sys.exit(app.exec())

if __name__ == '__main__':
    main()