import json
from time import perf_counter

from PySide6.QtCore import QSize
from PySide6.QtGui import (
    QGuiApplication,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
)
from PySide6.QtOpenGL import (
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
)


def main() -> None:
    app = QGuiApplication([])

    fmt = QSurfaceFormat()
    fmt.setVersion(3, 3)
    fmt.setProfile(
        QSurfaceFormat.OpenGLContextProfile.CoreProfile
    )
    fmt.setAlphaBufferSize(8)

    context = QOpenGLContext()
    context.setFormat(fmt)

    if not context.create():
        raise RuntimeError("OpenGL context creation failed")

    surface = QOffscreenSurface()
    surface.setFormat(context.format())
    surface.create()

    if not surface.isValid():
        raise RuntimeError("Offscreen surface creation failed")

    if not context.makeCurrent(surface):
        raise RuntimeError("Cannot activate OpenGL context")

    try:
        actual = context.format()

        print(json.dumps({
            "opengl_version": (
                f"{actual.majorVersion()}."
                f"{actual.minorVersion()}"
            ),
            "profile": str(actual.profile()),
            "is_opengl_es": context.isOpenGLES(),
            "surface_valid": surface.isValid(),
        }, indent=2))

        program = QOpenGLShaderProgram()

        vertex = """
        #version 330 core
        void main() {
            gl_Position = vec4(0.0, 0.0, 0.0, 1.0);
        }
        """

        fragment = """
        #version 330 core
        out vec4 color;
        void main() {
            color = vec4(0.2, 0.5, 1.0, 0.5);
        }
        """

        if not program.addShaderFromSourceCode(
            QOpenGLShader.ShaderTypeBit.Vertex,
            vertex,
        ):
            raise RuntimeError(program.log())

        if not program.addShaderFromSourceCode(
            QOpenGLShader.ShaderTypeBit.Fragment,
            fragment,
        ):
            raise RuntimeError(program.log())

        if not program.link():
            raise RuntimeError(program.log())

        print("GLSL compilation: PASS")

        functions = context.functions()
        functions.initializeOpenGLFunctions()

        for name, constant in (
            ("GL_VENDOR", 0x1F00),
            ("GL_RENDERER", 0x1F01),
            ("GL_VERSION", 0x1F02),
            ("GL_SHADING_LANGUAGE_VERSION", 0x8B8C),
        ):
            print(f"{name}: {functions.glGetString(constant)}")


        for width, height in (
            (800, 600),
            (1920, 1080),
            (2560, 1440),
            (3840, 2160),
        ):
            tick = perf_counter()

            fbo = QOpenGLFramebufferObject(
                QSize(width, height)
            )

            if not fbo.isValid() or not fbo.bind():
                raise RuntimeError("Framebuffer creation failed")

            functions.glViewport(0, 0, width, height)
            functions.glClearColor(0.0, 0.0, 0.0, 0.0)
            functions.glClear(0x00004000)

            image = fbo.toImage()

            if image.isNull():
                raise RuntimeError("Framebuffer readback failed")

            if not image.hasAlphaChannel():
                raise RuntimeError("Alpha channel missing")

            if image.pixelColor(0, 0).alpha() != 0:
                raise RuntimeError("Transparency lost")

            elapsed = (perf_counter() - tick) * 1000

            print(
                f"{width}x{height} | "
                f"RGBA PASS | {elapsed:.2f} ms"
            )

            fbo.release()
            del fbo

        del program

        print("OpenGL capability probe: PASS")

    finally:
        context.doneCurrent()
        surface.destroy()

    app.quit()


if __name__ == "__main__":
    main()
