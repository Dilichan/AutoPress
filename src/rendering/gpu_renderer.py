from array import array
from itertools import pairwise
from math import hypot

from PySide6.QtCore import QSize
from PySide6.QtGui import (
    QGuiApplication,
    QImage,
    QOffscreenSurface,
    QOpenGLContext,
    QSurfaceFormat,
)
from PySide6.QtOpenGL import (
    QOpenGLBuffer,
    QOpenGLFramebufferObject,
    QOpenGLShader,
    QOpenGLShaderProgram,
    QOpenGLVertexArrayObject,
)

from src.rendering.protocol import RenderRequest, RenderResponse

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



def build_instances(
    points: tuple[tuple[float, float], ...],
) -> array[float]:
    instances = array("f")
    distance = 0.0

    for first, second in pairwise(points):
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


class GpuRenderer:
    def __init__(self) -> None:
        if QGuiApplication.instance() is None:
            raise RuntimeError("QGuiApplication required")

        self._closed = False

        fmt = QSurfaceFormat()
        fmt.setVersion(3, 3)
        fmt.setProfile(
            QSurfaceFormat.OpenGLContextProfile.CoreProfile
        )
        fmt.setAlphaBufferSize(8)

        self._context = QOpenGLContext()
        self._context.setFormat(fmt)

        if not self._context.create():
            raise RuntimeError("OpenGL context creation failed")

        actual = self._context.format()

        if (actual.majorVersion(), actual.minorVersion()) < (3, 3):
            raise RuntimeError("OpenGL 3.3 required")

        if self._context.isOpenGLES():
            raise RuntimeError("Desktop OpenGL required")

        self._surface = QOffscreenSurface()
        self._surface.setFormat(actual)
        self._surface.create()

        if not self._surface.isValid():
            raise RuntimeError("Invalid offscreen surface")

        if not self._context.makeCurrent(self._surface):
            raise RuntimeError("Context activation failed")

        self._functions = self._context.functions()
        self._functions.initializeOpenGLFunctions()

        self._extra = self._context.extraFunctions()
        self._extra.initializeOpenGLFunctions()

        self._program = QOpenGLShaderProgram()

        for kind, source in (
            (QOpenGLShader.ShaderTypeBit.Vertex, VERTEX),
            (QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENT),
        ):
            if not self._program.addShaderFromSourceCode(kind, source):
                raise RuntimeError(self._program.log())

        if not self._program.link() or not self._program.bind():
            raise RuntimeError(self._program.log())

        self._viewport = self._uniform("viewport")
        self._ratio = self._uniform("pixel_ratio")
        self._count = self._uniform("instance_count")

        self._vao = QOpenGLVertexArrayObject()

        if not self._vao.create():
            raise RuntimeError("VAO creation failed")

        self._vao.bind()

        self._vbo = QOpenGLBuffer(
            QOpenGLBuffer.Type.VertexBuffer
        )

        if not self._vbo.create() or not self._vbo.bind():
            raise RuntimeError("VBO creation failed")

        for location, offset, count in (
            (0, 0, 2),
            (1, 8, 2),
            (2, 16, 1),
        ):
            self._program.enableAttributeArray(location)
            self._program.setAttributeBuffer(
                location, 0x1406, offset, count, 20
            )
            self._extra.glVertexAttribDivisor(location, 1)

        self._check_error()

        self._vbo.release()
        self._vao.release()
        self._program.release()
        self._context.doneCurrent()

    def _uniform(self, name: str) -> int:
        location = self._program.uniformLocation(name)

        if location < 0:
            raise RuntimeError(f"Missing uniform: {name}")

        return location

    def _check_error(self) -> None:
        error = self._functions.glGetError()

        if error:
            raise RuntimeError(f"OpenGL error: {error}")

    def render(self, request: RenderRequest) -> RenderResponse:
        if self._closed:
            raise RuntimeError("Renderer closed")

        width = request.physical_width
        height = request.physical_height

        vertices = build_instances(request.points)

        if not vertices:
            return RenderResponse(
                request_id=request.request_id,
                width=width,
                height=height,
                pixels=bytes(width * height * 4),
            )

        if not self._context.makeCurrent(self._surface):
            raise RuntimeError("Context activation failed")

        try:
            return self._render_current(request, vertices)
        finally:
            self._context.doneCurrent()

    def _render_current(
        self,
        request: RenderRequest,
        vertices: array[float],
    ) -> RenderResponse:
        width = request.physical_width
        height = request.physical_height

        fbo = QOpenGLFramebufferObject(QSize(width, height))

        if not fbo.isValid() or not fbo.bind():
            raise RuntimeError("Framebuffer creation failed")

        try:
            if not self._program.bind():
                raise RuntimeError("Shader binding failed")

            self._vao.bind()

            if not self._vbo.bind():
                raise RuntimeError("VBO binding failed")

            data = vertices.tobytes()
            self._vbo.allocate(data, len(data))

            gl = self._functions

            gl.glViewport(0, 0, width, height)
            gl.glUniform2f(self._viewport, float(width), float(height))
            gl.glUniform1f(self._ratio, request.pixel_ratio)
            gl.glUniform1i(self._count, len(vertices) // 5)

            gl.glEnable(0x0BE2)
            gl.glBlendFunc(1, 0x0303)

            gl.glClearColor(0.0, 0.0, 0.0, 0.0)
            gl.glClear(0x00004000)

            self._extra.glDrawArraysInstanced(
                0x0004, 0, 6, len(vertices) // 5
            )

            self._check_error()

            image = fbo.toImage().convertToFormat(
                QImage.Format.Format_RGBA8888_Premultiplied
            )

            self._check_error()

            if image.isNull() or not image.hasAlphaChannel():
                raise RuntimeError("Invalid rendered image")

            if image.width() != width or image.height() != height:
                raise RuntimeError("Unexpected image dimensions")

            if image.bytesPerLine() != width * 4:
                raise RuntimeError("Unexpected image stride")

            pixels = bytes(image.constBits())

            return RenderResponse(
                request_id=request.request_id,
                width=width,
                height=height,
                pixels=pixels,
            )
        finally:
            self._vbo.release()
            self._vao.release()
            self._program.release()
            fbo.release()
            del fbo

    def close(self) -> None:
        if self._closed:
            return

        self._closed = True

        if self._context.makeCurrent(self._surface):
            try:
                self._vbo.destroy()
                self._vao.destroy()
                self._program.removeAllShaders()
            finally:
                self._context.doneCurrent()

        self._surface.destroy()
