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

layout(location = 0) in vec2 first;
layout(location = 1) in vec2 second;
layout(location = 2) in float phase;
uniform int instance_count;

uniform vec2 viewport;
uniform float pixel_ratio;

out float along;
out float across;
out float local_along;
flat out float line_length;
flat out vec2 end_caps;

const vec2 corners[6] = vec2[6](
    vec2(0.0,  1.0),
    vec2(0.0, -1.0),
    vec2(1.0,  1.0),
    vec2(1.0,  1.0),
    vec2(0.0, -1.0),
    vec2(1.0, -1.0)
);

void main() {
    vec2 corner = corners[gl_VertexID];

    vec2 caps = vec2(
        gl_InstanceID == 0 ? 1.0 : 0.0,
        gl_InstanceID == instance_count - 1 ? 1.0 : 0.0
    );

    vec2 delta = second - first;
    float segment_length = length(delta);

    vec2 normal = vec2(-delta.y, delta.x)
        / max(segment_length, 0.0001);

    vec2 tangent = delta / segment_length;

    float start = -caps.x * 2.0;
    float end = segment_length + caps.y * 2.0;
    float local = mix(start, end, corner.x);

    vec2 position = first + tangent * local
        + normal * corner.y * 2.0;

    vec2 p = position * pixel_ratio / viewport * 2.0 - 1.0;

    gl_Position = vec4(p.x, -p.y, 0.0, 1.0);

    along = phase + local;
    local_along = local;
    line_length = segment_length;
    end_caps = caps;
    across = corner.y * 2.0;
}
"""


FRAGMENT = """
#version 330 core

in float along;
in float across;
in float local_along;
flat in float line_length;
flat in vec2 end_caps;

out vec4 color;

void main() {
    float phase = mod(along + 2.0, 12.0);

    vec2 q = vec2(
        abs(phase - 6.0) - 5.0,
        abs(across) - 1.0
    );

    float sd = length(max(q, vec2(0.0)))
        + min(max(q.x, q.y), 0.0);

    if (end_caps.x > 0.5) {
        sd = max(sd, -local_along - 1.0);
    }

    if (end_caps.y > 0.5) {
        sd = max(sd, local_along - line_length - 1.0);
    }

    float aa = max(fwidth(sd) * 0.5, 0.001);

    float alpha = 1.0 - smoothstep(-aa, aa, sd);

    if (alpha <= 0.0)
        discard;

    vec3 rgb = vec3(96.0, 165.0, 250.0) / 255.0;

    color = vec4(rgb * alpha, alpha);
}
"""


def build_vertices(
    points: list[tuple[int, int]],
) -> array:
    instances = array("f")
    distance = 0.0

    for first, second in zip(
        points, points[1:], strict=False
    ):
        x1, y1 = first
        x2, y2 = second

        length = hypot(x2 - x1, y2 - y1)

        if length == 0:
            continue

        instances.extend((
            x1, y1, x2, y2, distance % 12.0
        ))

        distance += length

    return instances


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

    extra = context.extraFunctions()
    extra.initializeOpenGLFunctions()

    if not hasattr(extra, "glDrawArraysInstanced"):
        raise RuntimeError("Instanced rendering unavailable")

    if not hasattr(extra, "glVertexAttribDivisor"):
        raise RuntimeError("Attribute divisors unavailable")


    program = QOpenGLShaderProgram()

    for kind, source in (
        (QOpenGLShader.ShaderTypeBit.Vertex, VERTEX),
        (QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENT),
    ):
        if not program.addShaderFromSourceCode(kind, source):
            raise RuntimeError(program.log())

    if not program.link() or not program.bind():
        raise RuntimeError(program.log())

    import os

    ratio = float(os.environ.get("AUTOPRESS_TEST_DPI", "1.0"))
    logical_width, logical_height = 1280, 720

    width = round(logical_width * ratio)
    height = round(logical_height * ratio)

    location = program.uniformLocation("pixel_ratio")

    if location < 0:
        raise RuntimeError("pixel_ratio uniform not found")

    functions.glUniform1f(location, float(ratio))

    print(f"pixel_ratio location: {location}")
    print(f"pixel_ratio value: {ratio}")
    print(f"Uniform GL error: {functions.glGetError()}")

    print(f"DPI: {ratio:.2f} | Framebuffer: {width}x{height}")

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
        (1, 8, 2),
        (2, 16, 1),
    ):
        program.enableAttributeArray(location)
        program.setAttributeBuffer(
            location, 0x1406, offset, count, 20
        )
        extra.glVertexAttribDivisor(location, 1)

    fbo = QOpenGLFramebufferObject(
        QSize(width, height)
    )

    if not fbo.isValid() or not fbo.bind():
        raise RuntimeError("Framebuffer failed")

    functions.glViewport(0, 0, width, height)
    functions.glEnable(0x0BE2)
    functions.glBlendFunc(1, 0x0303)

    rng = Random(42)

    for count in (1000,):
        points = [
            (
                rng.randrange(logical_width),
                rng.randrange(logical_height),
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

        points = [(100, 100), (1100, 100)]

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

        instance_count = len(vertices) // 5

        count_location = program.uniformLocation("instance_count")

        if count_location < 0:
            raise RuntimeError("instance_count uniform not found")

        functions.glUniform1i(count_location, instance_count)

        print(f"Instances: {instance_count}")
        print(f"Vertex data: {vertices.tolist()}")
        print(f"Instance GL error: {functions.glGetError()}")

        extra.glDrawArraysInstanced(
            0x0004, 0, 6, instance_count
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
            if not image.save("build/gpu_sdf_caps_fast_geometry.png"):
                raise RuntimeError("Geometry image save failed")

        if count == 1000:
            if not image.save(f"build/gpu_dpi_line_{ratio:.2f}.png"):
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

    print("GPU DPI prototype: PASS")


if __name__ == "__main__":
    main()
