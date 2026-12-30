import base64
import os
import re
import threading
from uuid import uuid4
from codeboxapi import CodeBox
from configs.setting import MEDIA_DIR


class CodeInterpreter:
    def __init__(self):
        self.output_files = ""
        self.output_codes = ""
        self._lock = threading.RLock()
        self.codebox = CodeBox(api_key="local")
        self.codebox.start()

    def reset_outputs(self):
        with self._lock:
            self.output_files = ""
            self.output_codes = ""

    # 添加获取 output_files 的方法
    def get_outputs(self):
        with self._lock:
            return self.output_files, self.output_codes

    def run(self, code: str):
        clean_code = re.sub(r'(```python|```py|```)\s*', '', code, flags=re.IGNORECASE)
        # 去除首尾的空白字符
        clean_code = clean_code.strip()
        # 去除多余的空行
        lines = [line for line in clean_code.split('\n') if line.strip()]
        # 将处理后的行重新组合成字符串
        cleaned_code = '\n'.join(lines)

        # CodeBox 实例是全局单例，串行执行，避免多请求同时改写 output_*
        with self._lock:
            self.output_files = ""
            self.output_codes = ""
            output = self.codebox.run(cleaned_code)

            if output.type == "image/png":
                os.makedirs(MEDIA_DIR, exist_ok=True)
                filename = os.path.join(MEDIA_DIR, f"image-{uuid4()}.png")
                decoded_image = base64.b64decode(output.content)

                # 将解码后的数据写入文件
                with open(filename, 'wb') as file:
                    file.write(decoded_image)

                # 生成图片的URL
                image_url = f"/media/{os.path.basename(filename)}"
                self.output_files = image_url
                self.output_codes = code

                return f"Image got send to the user. Markdown: ![image]({image_url})"
            return output.content


code_interpreter = CodeInterpreter()
