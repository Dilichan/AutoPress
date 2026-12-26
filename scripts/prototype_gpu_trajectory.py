from array import array
from math import hypot
from random import Random
from time import perf_counter

from PySide6.QtCore import QSize
from PySide6.QtGui import (
    QGuiApplication,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
    QVector2D,
)
from PySide6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)

VERTEX = """
#version 330 core

layout(location = 0) in vec2 position;
layout(location = 1) in float distance_along;
layout(location = 2) in float distance_across;

uniform vec2 viewport;

out float along;
out float across;

void main() {
    vec2 p = position / viewport * 2.0 - 1.0;
    gl_Position = vec4(p.x, -p.y, 0.0, 1.0);

    along = distance_along;
    across = distance_across;
}
"""

FRAGMENT = """
#version 330 core

in float along;
in float across;

out vec4 color;

void main() {
    float phase = mod(along, 12.0);

    float edge = 1.0 - smoothstep(
        0.5, 1.5, abs(across)
    );

    float dash = smoothstep(0.0, 0.75, phase)
        * (1.0 - smoothstep(7.25, 8.0, phase));

    float alpha = edge * dash;

    if (alpha <= 0.0)
        discard;

    color = vec4(
        vec3(0.376, 0.647, 0.980) * alpha,
        alpha
    );
}
"""


def build_vertices(
    points: list[tuple[int, int]],
) -> array:
    vertices = array("f")
    distance = 0.0
    radius = 2.0

    for first, second in zip(
        points, points[1:], strict=False
    ):
        x1, y1 = first
        x2, y2 = second

        dx = x2 - x1
        dy = y2 - y1
        length = hypot(dx, dy)

        if length == 0:
            continue

        nx = -dy / length * radius
        ny = dx / length * radius

        start = distance % 12.0
        end = start + length

        a = (x1 + nx, y1 + ny, start, radius)
        b = (x1 - nx, y1 - ny, start, -radius)
        c = (x2 + nx, y2 + ny, end, radius)
        d = (x2 - nx, y2 - ny, end, -radius)

        for vertex in (a, b, c, c, b, d):
            vertices.extend(vertex)

        distance += length

    return vertices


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
        raise RuntimeError("Context creation failed")

    surface = QOffscreenSurface()
    surface.setFormat(context.format())
    surface.create()

    if not context.makeCurrent(surface):
        raise RuntimeError("Context activation failed")

    functions = context.functions()
    functions.initializeOpenGLFunctions()

    program = QOpenGLShaderProgram()

    for kind, source in (
        (QOpenGLShader.ShaderTypeBit.Vertex, VERTEX),
        (QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENT),
    ):
        if not program.addShaderFromSourceCode(kind, source):
            raise RuntimeError(program.log())

    if not program.link() or not program.bind():
        raise RuntimeError(program.log())

    width, height = 2560, 1440

    program.setUniformValue(
        program.uniformLocation("viewport"), QVector2D(width, height)
    )

    vao = QOpenGLVertexArrayObject()

    if not vao.create():
        raise RuntimeError("VAO creation failed")

    vao.bind()

    vbo = QOpenGLBuffer(
        QOpenGLBuffer.Type.VertexBuffer
    )

    if not vbo.create() or not vbo.bind():
        raise RuntimeError("VBO creation failed")

    for location, offset, count in (
        (0, 0, 2),
        (1, 8, 1),
        (2, 12, 1),
    ):
        program.enableAttributeArray(location)
        program.setAttributeBuffer(
            location, 0x1406, offset, count, 16
        )

    fbo = QOpenGLFramebufferObject(
        QSize(width, height)
    )

    if not fbo.isValid() or not fbo.bind():
        raise RuntimeError("Framebuffer failed")

    functions.glViewport(0, 0, width, height)
    functions.glEnable(0x0BE2)
    functions.glBlendFunc(1, 0x0303)

    rng = Random(42)

    for count in (0, 1000, 10000, 100000):
        points = [
            (
                rng.randrange(width),
                rng.randrange(height),
            )
            for _ in range(count)
        ]

        if count == 0:
            points = [
                (100, 100),
                (900, 100),
                (900, 300),
                (500, 300),
                (500, 500),
                (100, 500),
                (900, 700),
                (100, 900),
                (900, 900),
                (100, 900),
                (100, 900),
                (500, 1100),
                (1200, 100),
                (1250, 1100),
                (1300, 100),
                (1800, 700),
                (2300, 100),
                (2800, 700),
                (1800, 1200),
                (-200, 1200),
            ]

        tick = perf_counter()
        vertices = build_vertices(points)
        data = vertices.tobytes()
        geometry_ms = (perf_counter() - tick) * 1000

        tick = perf_counter()
        vbo.allocate(data, len(data))
        functions.glFinish()
        upload_ms = (perf_counter() - tick) * 1000

        functions.glClearColor(0.0, 0.0, 0.0, 0.0)
        functions.glClear(0x00004000)

        tick = perf_counter()

        functions.glDrawArrays(
            0x0004, 0, len(vertices) // 4
        )

        functions.glFinish()
        render_ms = (perf_counter() - tick) * 1000

        tick = perf_counter()
        image = fbo.toImage()
        readback_ms = (perf_counter() - tick) * 1000

        if image.isNull() or not image.hasAlphaChannel():
            raise RuntimeError("Invalid rendered image")

        error = functions.glGetError()

        if error:
            raise RuntimeError(f"OpenGL error: {error}")

        print(
            f"Points: {count:>7} | "
            f"Geometry: {geometry_ms:8.2f} ms | "
            f"Upload: {upload_ms:8.2f} ms | "
            f"Render: {render_ms:8.2f} ms | "
            f"Readback: {readback_ms:8.2f} ms | "
            f"VBO: {len(data) / 1048576:.2f} MB"
        )

        if count == 0:
            if not image.save("build/gpu_geometry.png"):
                raise RuntimeError("Geometry image save failed")

        if count == 1000:
            if not image.save("build/gpu_trajectory.png"):
                raise RuntimeError("Image save failed")

    fbo.release()
    del fbo

    vbo.release()
    vbo.destroy()
    vao.release()
    vao.destroy()

    program.release()
    del program

    context.doneCurrent()
    surface.destroy()
    app.quit()

    print("GPU trajectory prototype: PASS")


if __name__ == "__main__":
    main()
