"""Rendu des solides hors écran : OpenGL dessine dans une image, que Qt affiche ensuite comme n'importe quelle image.

La fenêtre du logiciel ne dépend donc jamais du pilote graphique : s'il manque, seule la vue solide est indisponible.
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage, QMatrix4x4, QOffscreenSurface, QOpenGLContext, QSurfaceFormat, QVector3D, QVector4D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLFramebufferObject, QOpenGLFramebufferObjectFormat, QOpenGLShader, QOpenGLShaderProgram, QOpenGLVertexArrayObject

from ..domaine.erreurs import ErreurCharpente

GL_TRIANGLES, GL_LINES, GL_FLOAT, GL_DEPTH_TEST, GL_POLYGON_OFFSET_FILL, GL_COLOR, GL_DEPTH, GL_MULTISAMPLE, GL_BLEND = 4, 1, 0x1406, 0x0B71, 0x8037, 0x4000, 0x100, 0x809D, 0x0BE2

SOMMETS = """
attribute highp vec3 pos; attribute highp vec3 nor; attribute lowp vec4 coul;
uniform highp mat4 mvp; uniform highp vec4 plan;
varying mediump vec3 n; varying lowp vec4 c; varying highp float d;
void main() { gl_Position = mvp * vec4(pos, 1.0); n = nor; c = coul; d = dot(vec4(pos, 1.0), plan); }
"""
FRAGMENTS = """
uniform mediump vec3 oeil; uniform mediump float eclaire;
varying mediump vec3 n; varying lowp vec4 c; varying highp float d;
void main() {
  if (d > 0.0) discard;
  mediump vec3 v = c.rgb;
  if (eclaire > 0.5) {
    mediump vec3 m = normalize(n);
    mediump float k = abs(dot(m, oeil));
    mediump float z = 0.5 + 0.5 * m.z;
    v = c.rgb * (0.42 + 0.44 * k + 0.20 * z);
  }
  gl_FragColor = vec4(v, c.a);
}
"""


class RenduIndisponible(ErreurCharpente):
    pass


class RenduGL:
    def __init__(self):
        f = QSurfaceFormat()
        f.setDepthBufferSize(24)
        self.ctx = QOpenGLContext()
        self.ctx.setFormat(f)
        if not self.ctx.create():
            raise RenduIndisponible("Le pilote graphique ne fournit pas OpenGL : la vue solide est indisponible sur ce poste. La vue filaire reste utilisable.")
        self.surface = QOffscreenSurface()
        self.surface.setFormat(self.ctx.format())
        self.surface.create()
        if not self.ctx.makeCurrent(self.surface):
            raise RenduIndisponible("OpenGL ne démarre pas sur ce poste : la vue solide est indisponible.")
        v = self.ctx.format()
        if (v.majorVersion(), v.minorVersion()) < (2, 0) or not QOpenGLFramebufferObject.hasOpenGLFramebufferObjects():
            raise RenduIndisponible(f"OpenGL {v.majorVersion()}.{v.minorVersion()} est trop ancien pour la vue solide (2.0 au moins).")
        self.version = f"OpenGL {v.majorVersion()}.{v.minorVersion()}"
        self.gl = self.ctx.functions()
        self.prog = QOpenGLShaderProgram()
        ok = self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Vertex, SOMMETS) and self.prog.addShaderFromSourceCode(QOpenGLShader.ShaderTypeBit.Fragment, FRAGMENTS)
        for i, a in enumerate(("pos", "nor", "coul")):
            self.prog.bindAttributeLocation(a, i)
        if not ok or not self.prog.link():
            raise RenduIndisponible("Le pilote graphique refuse le programme de rendu : " + self.prog.log()[:300])
        self.vao = QOpenGLVertexArrayObject()
        self.a_vao = self.vao.create()
        self.lots = {}
        self.fbo = None
        for nom in ("faces", "aretes"):
            t = [QOpenGLBuffer(QOpenGLBuffer.Type.VertexBuffer) for _ in range(2)]
            for b in t:
                b.create()
            self.lots[nom] = [*t, 0]

    def charger(self, nom: str, geometrie: np.ndarray, couleurs: np.ndarray):
        """geometrie : (n, 6) position et normale. couleurs : (n, 4) octets."""
        self.ctx.makeCurrent(self.surface)
        lot = self.lots[nom]
        lot[2] = len(geometrie)
        for b, x in ((lot[0], geometrie.astype(np.float32)), (lot[1], couleurs.astype(np.uint8))):
            b.bind()
            b.allocate(x.tobytes(), x.nbytes)
            b.release()

    def recolorer(self, nom: str, couleurs: np.ndarray):
        self.ctx.makeCurrent(self.surface)
        b = self.lots[nom][1]
        b.bind()
        x = couleurs.astype(np.uint8)
        b.write(0, x.tobytes(), x.nbytes)
        b.release()

    def rendre(self, l: int, h: int, mvp: np.ndarray, oeil, fond=(0.965, 0.972, 0.976), coupe=None, aretes=True) -> QImage:
        self.ctx.makeCurrent(self.surface)
        gl = self.gl
        if self.fbo is None or self.fbo.size() != QSize(l, h):
            f = QOpenGLFramebufferObjectFormat()
            f.setAttachment(QOpenGLFramebufferObject.Attachment.Depth)
            f.setSamples(4)
            self.fbo = QOpenGLFramebufferObject(QSize(l, h), f)
            if not self.fbo.isValid():
                self.fbo = None
                raise RenduIndisponible("La carte graphique refuse cette taille d'image.")
        self.fbo.bind()
        gl.glViewport(0, 0, l, h)
        gl.glClearColor(*fond, 1.0)
        gl.glClear(GL_COLOR | GL_DEPTH)
        gl.glEnable(GL_DEPTH_TEST)
        gl.glEnable(GL_MULTISAMPLE)
        gl.glEnable(GL_POLYGON_OFFSET_FILL)
        gl.glPolygonOffset(1.0, 1.0)
        if self.a_vao:
            self.vao.bind()
        p = self.prog
        p.bind()
        p.setUniformValue(p.uniformLocation("mvp"), QMatrix4x4([float(x) for x in np.asarray(mvp).ravel()]))
        p.setUniformValue(p.uniformLocation("oeil"), QVector3D(*map(float, oeil)))
        p.setUniformValue(p.uniformLocation("plan"), QVector4D(*map(float, coupe if coupe is not None else (0, 0, 0, -1))))
        for nom, mode, ecl in (("faces", GL_TRIANGLES, 1.0), *([("aretes", GL_LINES, 0.0)] if aretes else [])):
            geo, coul, n = self.lots[nom]
            if not n:
                continue
            p.setUniformValue1f(p.uniformLocation("eclaire"), ecl) if hasattr(p, "setUniformValue1f") else p.setUniformValue(p.uniformLocation("eclaire"), float(ecl))
            geo.bind()
            for i, dec in ((0, 0), (1, 12)):
                p.enableAttributeArray(i)
                p.setAttributeBuffer(i, GL_FLOAT, dec, 3, 24)
            geo.release()
            coul.bind()
            p.enableAttributeArray(2)
            p.setAttributeBuffer(2, 0x1401, 0, 4, 4)
            coul.release()
            gl.glDrawArrays(mode, 0, n)
        p.release()
        if self.a_vao:
            self.vao.release()
        self.fbo.release()
        return self.fbo.toImage().convertToFormat(QImage.Format.Format_RGB32)
