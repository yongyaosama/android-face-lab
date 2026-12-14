"""检查本机是否具备运行实验工具的环境。只读：不连手机、不写 evidence 目录。"""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'tools'))


def main():
    print('=== FaceLab 工程环境检查 ===')
    print(f'工程目录         {ROOT}')

    python_ok = sys.version_info[:2] >= (3, 9)
    print(f'Python           {sys.version.split()[0]}  ({sys.executable})')
    if not python_ok:
        print('  ! 需要 Python 3.9 或更高版本')

    adb = None
    try:
        import performance
        adb = performance.ADB
    except Exception as error:  # noqa: BLE001 - 诊断脚本要报告任何加载失败
        print(f'  ! 无法加载 tools/performance.py：{error}')

    adb_ok = False
    if adb is not None:
        print(f'ADB              {adb}')
        try:
            result = subprocess.run(
                [str(adb), 'version'], capture_output=True, text=True,
                timeout=20, encoding='utf-8', errors='replace',
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            first = (result.stdout or result.stderr).strip().splitlines()
            if result.returncode == 0 and first:
                adb_ok = True
                print(f'  adb 可用：{first[0]}')
            else:
                print('  ! adb 存在但无法执行')
        except (OSError, subprocess.SubprocessError) as error:
            print(f'  ! 无法执行 adb：{error}')

    if not adb_ok:
        print('  设置 adb 的方法（任选一种）：')
        print('    1. 把 platform-tools 目录加入 PATH')
        print('    2. set ANDROID_SDK_ROOT=D:\\Android\\Sdk')
        print('    3. 在工程根目录 local.properties 写 sdk.dir=D:\\\\Android\\\\Sdk')
        print('    4. set FACELAB_ADB=D:\\Android\\Sdk\\platform-tools\\adb.exe')

    apk = ROOT / 'app/build/outputs/apk/debug/app-debug.apk'
    if apk.exists():
        print(f'调试APK          已存在（{apk.stat().st_size / 1024 / 1024:.1f} MiB）')
    else:
        print('调试APK          尚未构建（运行 gradlew.bat assembleDebug）')
    package = ROOT / 'models/buffalo_sc.zip'
    print('buffalo_sc.zip   ' + ('已存在' if package.exists() else
                              '缺失（assets 中已有模型，仅重新提取模型时需要）'))
    properties = ROOT / 'local.properties'
    print('local.properties ' + ('已存在' if properties.exists() else
                              '缺失（用 Android Studio 打开工程后自动生成）'))
    if properties.exists():
        for line in properties.read_text(encoding='utf-8', errors='replace').splitlines():
            if line.strip().startswith(('sdk.dir', 'ndk.dir')):
                print(f'  {line.strip()}')
    for module in ('onnxruntime', 'onnx', 'torch'):
        try:
            __import__(module)
            print(f'可选依赖         {module} 已安装')
        except ImportError:
            print(f'可选依赖         {module} 未安装（仅模型导出脚本需要）')

    print()
    if adb_ok and python_ok:
        print('结论：环境就绪，可以双击“开始性能测试.cmd”等一键脚本。')
        return 0
    print('结论：请先按上面的提示补齐缺项，再运行一键脚本。')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
