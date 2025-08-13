from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file, abort, Response, g
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
import time
from datetime import datetime, timedelta
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from sqlalchemy import inspect
import uuid
import json
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = 'tu_clave_secreta_aqui_cambiar_en_produccion'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///paqueteria.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ECHO'] = True  # Para ver las consultas SQL en la consola
db = SQLAlchemy(app)
migrate = Migrate(app, db)

app.config['SESSION_TIMEOUT_MINUTES'] = 10  # Tiempo de inactividad en minutos

# Middleware para validar tiempo de sesión
@app.before_request
def validar_tiempo_sesion():
    """Valida si la sesión ha expirado por inactividad"""
    # Rutas que no requieren validación de sesión
    rutas_publicas = ['login', 'static']
    
    if request.endpoint in rutas_publicas:
        return
    
    # Si hay una sesión activa, validar tiempo
    if 'user_id' in session and 'ultimo_acceso' in session:
        tiempo_actual = datetime.utcnow().timestamp()
        ultimo_acceso = session['ultimo_acceso']
        tiempo_inactivo = (tiempo_actual - ultimo_acceso) / 60  # minutos
        
        if tiempo_inactivo > app.config['SESSION_TIMEOUT_MINUTES']:
            # Cerrar sesión por inactividad
            if 'sesion_id' in session:
                sesion_actual = SesionUsuario.query.get(session['sesion_id'])
                if sesion_actual and sesion_actual.activa:
                    sesion_actual.cerrar_sesion('inactividad')
            
            # Limpiar sesión y redirigir al login sin mensaje
            session.clear()
            return redirect(url_for('login'))
        else:
            # Actualizar último acceso si la sesión sigue activa
            session['ultimo_acceso'] = tiempo_actual

# Decoradores de autenticación
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Debes iniciar sesión para acceder a esta página', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                flash('Debes iniciar sesión para acceder a esta página', 'error')
                return redirect(url_for('login'))
            
            user = Usuario.query.get(session['user_id'])
            if not user or user.rol not in roles:
                flash('No tienes permisos para acceder a esta página', 'error')
                return redirect(url_for('index'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

# Modelos de la base de datos
class SesionUsuario(db.Model):
    """Modelo para auditoría de sesiones de usuario"""
    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)
    fecha_inicio = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    fecha_fin = db.Column(db.DateTime, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)  # IPv4 o IPv6
    user_agent = db.Column(db.Text, nullable=True)
    duracion_minutos = db.Column(db.Integer, nullable=True)
    tipo_cierre = db.Column(db.String(20), nullable=True)  # 'manual', 'inactividad', 'forzado'
    activa = db.Column(db.Boolean, default=True)
    
    # Relación con Usuario
    usuario = db.relationship('Usuario', backref='sesiones')
    
    def calcular_duracion(self):
        """Calcula la duración de la sesión en minutos"""
        if self.fecha_fin:
            delta = self.fecha_fin - self.fecha_inicio
            self.duracion_minutos = int(delta.total_seconds() / 60)
        return self.duracion_minutos
    
    def cerrar_sesion(self, tipo_cierre='manual'):
        """Cierra la sesión actual"""
        self.fecha_fin = datetime.utcnow()
        self.tipo_cierre = tipo_cierre
        self.activa = False
        self.calcular_duracion()
        db.session.commit()
    
    def __repr__(self):
        return f'<SesionUsuario {self.usuario.username} - {self.fecha_inicio}>'

class Usuario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(120), nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    apellido = db.Column(db.String(100), nullable=False)
    rol = db.Column(db.String(20), nullable=False, default='cliente')  # admin, operador, cliente, mensajero, agente_sucursal
    activo = db.Column(db.Boolean, default=True)
    fecha_creacion = db.Column(db.DateTime, default=datetime.utcnow)
    cliente_id = db.Column(db.Integer, db.ForeignKey('cliente.id'), nullable=True)  # Solo para rol cliente
    
    # Nuevos campos para roles de entrega
    sucursal_id = db.Column(db.Integer, db.ForeignKey('sucursal_entrega.id'), nullable=True)  # Para agentes de sucursal
    telefono = db.Column(db.String(20), nullable=True)
    cedula = db.Column(db.String(20), nullable=True)
    direccion = db.Column(db.Text, nullable=True)
    
    # Información adicional para mensajeros y agentes
    codigo_empleado = db.Column(db.String(20), unique=True, nullable=True)
    fecha_contratacion = db.Column(db.DateTime, nullable=True)
    supervisor_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=True)
    
    # Relaciones
    supervisor = db.relationship('Usuario', remote_side=[id], backref='subordinados')
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    def __repr__(self):
        return f'<Usuario {self.username}>'

class Cliente(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    codigo_cliente = db.Column(db.String(20), unique=True, nullable=False)  # Código generado automáticamente
    
    # Información personal
    nombre = db.Column(db.String(100), nullable=False)
    apellidos = db.Column(db.String(200), nullable=False)  # Apellidos completos
    cedula = db.Column(db.String(15), unique=True, nullable=False)  # Formato: 1-1777-2569
    
    # Contacto
    telefono_principal = db.Column(db.String(20), nullable=False)
    telefono_secundario = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    
    # Ubicación (Costa Rica)
    provincia = db.Column(db.String(50), nullable=False)
    canton = db.Column(db.String(50), nullable=False)
    distrito = db.Column(db.String(50), nullable=False)
    direccion_exacta = db.Column(db.Text, nullable=False)
    
    # Preferencias de entrega
    tipo_entrega = db.Column(db.String(20), nullable=False)  # 'sucursal' o 'domicilio'
    
    # Campos de compatibilidad (mantener para no romper código existente)
    telefono = db.Column(db.String(20), nullable=True)  # Mapear a telefono_principal
    direccion = db.Column(db.Text, nullable=True)  # Mapear a direccion_completa
    apellido = db.Column(db.String(100), nullable=True)  # Mapear a apellidos
    
    # Metadatos
    fecha_registro = db.Column(db.DateTime, default=datetime.utcnow)
    activo = db.Column(db.Boolean, default=True)
    
    # Relaciones
    paquetes = db.relationship('Paquete', backref='cliente', lazy=True)

    def __init__(self, **kwargs):
        super(Cliente, self).__init__(**kwargs)
        # Generar código de cliente automáticamente si no se proporciona
        if not self.codigo_cliente:
            self.codigo_cliente = self.generar_codigo_cliente()
        
        # Mapear campos de compatibilidad
        if self.telefono_principal and not self.telefono:
            self.telefono = self.telefono_principal
        if self.apellidos and not self.apellido:
            self.apellido = self.apellidos.split()[0] if self.apellidos else ''
        if not self.direccion:
            self.direccion = self.direccion_completa

    @property
    def direccion_completa(self):
        """Retorna la dirección completa formateada"""
        return f"{self.direccion_exacta}, {self.distrito}, {self.canton}, {self.provincia}"

    @property
    def nombre_completo(self):
        """Retorna el nombre completo"""
        return f"{self.nombre} {self.apellidos}"

    def generar_codigo_cliente(self):
        """Genera un código único para el cliente"""
        import random
        import string
        
        # Formato: CLI-XXXXXX (6 dígitos)
        while True:
            codigo = f"CLI-{''.join(random.choices(string.digits, k=6))}"
            # Verificar que no exista
            if not Cliente.query.filter_by(codigo_cliente=codigo).first():
                return codigo

    @staticmethod
    def validar_cedula(cedula):
        """Valida el formato de cédula costarricense"""
        import re
        # Formato: X-XXXX-XXXX (ej: 1-1777-2569)
        patron = r'^\d{1,2}-\d{4}-\d{4}$'
        return bool(re.match(patron, cedula))

    def __repr__(self):
        return f'<Cliente {self.codigo_cliente}: {self.nombre} {self.apellidos}>'

# Datos de divisiones administrativas de Costa Rica
COSTA_RICA_DIVISIONES = {
    "San José": {
        "San José": ["Carmen", "Merced", "Hospital", "Catedral", "Zapote", "San Francisco de Dos Ríos", "La Uruca", "Mata Redonda", "Pavas", "Hatillo", "San Sebastián"],
        "Escazú": ["Escazú", "San Antonio", "San Rafael"],
        "Desamparados": ["Desamparados", "San Miguel", "San Juan de Dios", "San Rafael Arriba", "San Antonio", "Frailes", "Patarrá", "San Cristóbal", "Rosario", "Damas", "San Rafael Abajo", "Gravilias", "Los Guido"],
        "Puriscal": ["Santiago", "Mercedes Sur", "Barbacoas", "Grifo Alto", "San Rafael", "Candelarita", "Desamparaditos", "San Antonio", "Chires"],
        "Tarrazú": ["San Marcos", "San Lorenzo", "San Carlos"],
        "Aserrí": ["Aserrí", "Tarbaca", "Vuelta de Jorco", "San Gabriel", "Legua", "Monterrey", "Salitrillos"],
        "Mora": ["Colón", "Guayabo", "Tabarcia", "Piedras Negras", "Picagres", "Jaris"],
        "Goicoechea": ["Guadalupe", "San Francisco", "Calle Blancos", "Mata de Plátano", "Ipís", "Rancho Redondo", "Purral"],
        "Santa Ana": ["Santa Ana", "Salitral", "Pozos", "Uruca", "Piedades", "Brasil"],
        "Alajuelita": ["Alajuelita", "San Josecito", "San Antonio", "Concepción", "San Felipe"],
        "Vázquez de Coronado": ["San Isidro", "San Rafael", "Dulce Nombre de Jesús", "Patalillo", "Cascajal"],
        "Acosta": ["San Ignacio", "Guaitil", "Palmichal", "Cangrejal", "Sabanillas"],
        "Tibás": ["San Juan", "Cinco Esquinas", "Anselmo Llorente", "León XIII", "Colima"],
        "Moravia": ["San Vicente", "San Jerónimo", "La Trinidad"],
        "Montes de Oca": ["San Pedro", "Sabanilla", "Mercedes", "San Rafael"],
        "Turrubares": ["San Pablo", "San Pedro", "San Juan de Mata", "San Luis", "Carara"],
        "Dota": ["Santa María", "Jardín", "Copey"],
        "Curridabat": ["Curridabat", "Granadilla", "Sánchez", "Tirrases"],
        "Pérez Zeledón": ["San Isidro de El General", "El General", "Daniel Flores", "Rivas", "San Pedro", "Platanares", "Pejibaye", "Cajón", "Barú", "Río Nuevo", "Páramo"]
    },
    "Alajuela": {
        "Alajuela": ["Alajuela", "San José", "Carrizal", "San Antonio", "Guácima", "San Isidro", "Sabanilla", "San Rafael", "Río Segundo", "Desamparados", "Turrúcares", "Tambor", "Garita", "Sarapiquí"],
        "San Ramón": ["San Ramón", "Santiago", "San Juan", "Piedades Norte", "Piedades Sur", "San Rafael", "San Isidro", "Ángeles", "Alfaro", "Volio", "Concepción", "Zapotal", "Peñas Blancas"],
        "Grecia": ["Grecia", "San Isidro", "San José", "San Roque", "Tacares", "Río Cuarto", "Puente de Piedra", "Bolívar"],
        "San Mateo": ["San Mateo", "Desmonte", "Jesús María"],
        "Atenas": ["Atenas", "Jesús", "Mercedes", "San Isidro", "Concepción", "San José", "Santa Eulalia", "Escobal"],
        "Naranjo": ["Naranjo", "San Miguel", "San José", "Cirrí Sur", "San Jerónimo", "San Juan", "El Rosario", "Palmitos"],
        "Palmares": ["Palmares", "Zaragoza", "Buenos Aires", "Santiago", "Candelaria", "Esquipulas", "La Granja"],
        "Poás": ["San Pedro", "San Juan", "San Rafael", "Carrillos", "Sabana Redonda"],
        "Orotina": ["Orotina", "El Mastate", "Hacienda Vieja", "Coyolar", "La Ceiba"],
        "San Carlos": ["Quesada", "Florencia", "Buenavista", "Aguas Zarcas", "Venecia", "Pital", "La Fortuna", "La Tigra", "La Palmera", "Venado", "Cutris", "Monterrey", "Pocosol"]
    },
    "Cartago": {
        "Cartago": ["Oriental", "Occidental", "Carmen", "San Nicolás", "Aguacaliente", "Guadalupe", "Corralillo", "Tierra Blanca", "Dulce Nombre", "Llano Grande", "Quebradilla"],
        "Paraíso": ["Paraíso", "Santiago", "Orosi", "Cachí", "Llanos de Santa Lucía"],
        "La Unión": ["Tres Ríos", "San Diego", "San Juan", "San Rafael", "Concepción", "Dulce Nombre", "San Ramón", "Río Azul"],
        "Jiménez": ["Juan Viñas", "Tucurrique", "Pejibaye"],
        "Turrialba": ["Turrialba", "La Suiza", "Peralta", "Santa Cruz", "Santa Teresita", "Pavones", "Tuis", "Tayutic", "Santa Rosa", "Tres Equis", "La Isabel", "Chirripó"],
        "Alvarado": ["Pacayas", "Cervantes", "Capellades"],
        "Oreamuno": ["San Rafael", "Cot", "Potrero Cerrado", "Cipreses", "Santa Rosa"],
        "El Guarco": ["El Tejar", "San Isidro", "Tobosi", "Patio de Agua"]
    },
    "Heredia": {
        "Heredia": ["Heredia", "Mercedes", "San Francisco", "Ulloa", "Varablanca"],
        "Barva": ["Barva", "San Pedro", "San Pablo", "San Roque", "Santa Lucía", "San José de la Montaña"],
        "Santo Domingo": ["Santo Domingo", "San Vicente", "San Miguel", "Paracito", "Santo Tomás", "Santa Rosa", "Tures", "Pará"],
        "Santa Bárbara": ["Santa Bárbara", "San Pedro", "San Juan", "Jesús", "Santo Domingo", "Purabá"],
        "San Rafael": ["San Rafael", "San Josecito", "Santiago", "Ángeles", "Concepción"],
        "San Isidro": ["San Isidro", "San José", "Concepción", "San Francisco"],
        "Belén": ["San Antonio", "La Ribera", "La Asunción"],
        "Flores": ["San Joaquín", "Barrantes", "Llorente"],
        "San Pablo": ["San Pablo", "Rincón de Sabanilla"],
        "Sarapiquí": ["Puerto Viejo", "La Virgen", "Horquetas", "Llanuras del Gaspar", "Cureña"]
    },
    "Guanacaste": {
        "Liberia": ["Liberia", "Cañas Dulces", "Mayorga", "Nacascolo", "Curubandé"],
        "Nicoya": ["Nicoya", "Mansión", "San Antonio", "Quebrada Honda", "Sámara", "Nosara", "Belén de Nosarita"],
        "Santa Cruz": ["Santa Cruz", "Bolívar", "Veintisiete de Abril", "Tempate", "Cartagena", "Cuajiniquil", "Diriá", "Cabo Velas", "Tamarindo"],
        "Bagaces": ["Bagaces", "La Fortuna", "Mogote", "Río Naranjo"],
        "Carrillo": ["Filadelfia", "Palmira", "Sardinal", "Belén"],
        "Cañas": ["Cañas", "Palmira", "San Miguel", "Bebedero", "Porozal"],
        "Abangares": ["Las Juntas", "Sierra", "San Juan", "Colorado"],
        "Tilarán": ["Tilarán", "Quebrada Grande", "Tronadora", "Santa Rosa", "Líbano", "Tierras Morenas", "Arenal"],
        "Nandayure": ["Carmona", "Santa Rita", "Zapotal", "San Pablo", "Porvenir", "Bejuco"],
        "La Cruz": ["La Cruz", "Santa Cecilia", "La Garita", "Santa Elena"],
        "Hojancha": ["Hojancha", "Monte Romo", "Puerto Carrillo", "Huacas"]
    },
    "Puntarenas": {
        "Puntarenas": ["Puntarenas", "Pitahaya", "Chomes", "Lepanto", "Paquera", "Manzanillo", "Guacimal", "Barranca", "Monte Verde", "Isla del Coco", "Cóbano", "Chacarita", "Chira", "Acapulco", "El Roble", "Arancibia"],
        "Esparza": ["Espíritu Santo", "San Juan Grande", "Macacona", "San Rafael", "San Jerónimo", "Caldera"],
        "Buenos Aires": ["Buenos Aires", "Volcán", "Potrero Grande", "Boruca", "Pilas", "Colinas", "Chánguena", "Biolley", "Brunka"],
        "Montes de Oro": ["Miramar", "La Unión", "San Isidro"],
        "Osa": ["Puerto Cortés", "Palmar", "Sierpe", "Bahía Ballena", "Piedras Blancas"],
        "Quepos": ["Quepos", "Savegre", "Naranjito"],
        "Golfito": ["Golfito", "Puerto Jiménez", "Guaycará", "Pavón"],
        "Coto Brus": ["San Vito", "Sabalito", "Aguabuena", "Limoncito", "Pittier", "Gutiérrez Braun"],
        "Parrita": ["Parrita"],
        "Corredores": ["Corredor", "La Cuesta", "Canoas", "Laurel"],
        "Garabito": ["Jacó", "Tárcoles"]
    },
    "Limón": {
        "Limón": ["Limón", "Valle La Estrella", "Río Blanco", "Matama"],
        "Pococí": ["Guápiles", "Jiménez", "Rita", "Roxana", "Cariari", "Colorado"],
        "Siquirres": ["Siquirres", "Pacuarito", "Florida", "Germania", "El Cairo", "Alegría"],
        "Talamanca": ["Bratsi", "Sixaola", "Cahuita", "Telire"],
        "Matina": ["Matina", "Batán", "Carrandi"],
        "Guácimo": ["Guácimo", "Mercedes", "Pocora", "Río Jiménez", "Duacarí"]
    }
}

class Lote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    numero_lote = db.Column(db.String(50), unique=True, nullable=False)
    numero_guia = db.Column(db.String(100), nullable=False)  # Número de guía obligatorio
    tipo_lote = db.Column(db.String(20), nullable=False)  # 'recepcion' o 'despacho'
    estado = db.Column(db.String(20), default='abierto')  # 'abierto' o 'cerrado'
    fecha_apertura = db.Column(db.DateTime, default=datetime.utcnow)
    fecha_cierre = db.Column(db.DateTime, nullable=True)
    usuario_apertura_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)
    usuario_cierre_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=True)
    total_paquetes = db.Column(db.Integer, default=0)
    total_libras = db.Column(db.Float, default=0.0)
    total_precio = db.Column(db.Float, default=0.0)
    notas = db.Column(db.Text, nullable=True)
    
    # Campos específicos para lotes de despacho
    destino_despacho = db.Column(db.String(20), nullable=True)  # 'domicilio' o 'sucursal'
    mensajero_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=True)  # Solo para despacho a domicilio
    
    # Relaciones
    paquetes = db.relationship('Paquete', backref='lote', lazy=True)
    usuario_apertura = db.relationship('Usuario', foreign_keys=[usuario_apertura_id], backref='lotes_abiertos')
    usuario_cierre = db.relationship('Usuario', foreign_keys=[usuario_cierre_id], backref='lotes_cerrados')
    mensajero = db.relationship('Usuario', foreign_keys=[mensajero_id], backref='lotes_asignados')
    
    def __init__(self, **kwargs):
        super(Lote, self).__init__(**kwargs)
        if not self.numero_lote:
            self.numero_lote = self.generar_numero_lote()
    
    def generar_numero_lote(self):
        """Generar número de lote único"""
        import random
        prefijo = 'REC' if self.tipo_lote == 'recepcion' else 'DES'
        fecha = datetime.now().strftime('%Y%m%d')
        numero = f"{prefijo}-{fecha}-{random.randint(1000, 9999)}"
        
        # Verificar unicidad
        while Lote.query.filter_by(numero_lote=numero).first():
            numero = f"{prefijo}-{fecha}-{random.randint(1000, 9999)}"
        
        return numero
    
    def actualizar_totales(self):
        """Actualizar totales del lote basado en paquetes asociados"""
        paquetes = Paquete.query.filter_by(lote_id=self.id).all()
        self.total_paquetes = len(paquetes)
        self.total_libras = sum(p.peso_libras for p in paquetes)
        self.total_precio = sum(p.precio_total for p in paquetes)
        db.session.commit()

class Paquete(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    numero_seguimiento = db.Column(db.String(50), unique=True, nullable=False)
    warehouse_code = db.Column(db.String(50), unique=True, nullable=False)
    descripcion = db.Column(db.Text, nullable=False)
    peso_libras = db.Column(db.Float, nullable=False)
    tipo_libra = db.Column(db.String(20), nullable=False)
    tipo_entrega = db.Column(db.String(50), nullable=False)
    precio_total = db.Column(db.Float, nullable=False)
    
    # Información del cliente autocompletada
    cliente_direccion = db.Column(db.Text, nullable=True)
    cliente_telefono = db.Column(db.String(20), nullable=True)
    cliente_provincia = db.Column(db.String(50), nullable=True)
    
    # Campos opcionales/compatibilidad
    dimensiones = db.Column(db.String(100), nullable=True)
    origen = db.Column(db.String(100), nullable=True)
    destino = db.Column(db.Text, nullable=True)
    notas = db.Column(db.Text, nullable=True)
    
    fecha_registro = db.Column(db.DateTime, default=datetime.utcnow)
    fecha_entrega = db.Column(db.DateTime, nullable=True)  # Fecha de entrega del paquete
    estado = db.Column(db.String(50), default='recibido_miami')
    cliente_id = db.Column(db.Integer, db.ForeignKey('cliente.id'), nullable=False)
    lote_id = db.Column(db.Integer, db.ForeignKey('lote.id'), nullable=True)
    
    # Nuevos campos para trazabilidad completa
    precio_por_libra = db.Column(db.Float, nullable=False, default=7.0)
    sucursal_entrega_id = db.Column(db.Integer, db.ForeignKey('sucursal_entrega.id'), nullable=True)
    numero_guia = db.Column(db.String(50), nullable=True)  # Número de guía del lote
    recibo_numero = db.Column(db.String(50), nullable=True)  # Se genera al entregar
    
    # Estados de trazabilidad con fechas específicas
    fecha_recibido_miami = db.Column(db.DateTime, nullable=True)
    fecha_procesado_miami = db.Column(db.DateTime, nullable=True)
    fecha_transito_cr = db.Column(db.DateTime, nullable=True)
    fecha_centro_distribucion = db.Column(db.DateTime, nullable=True)
    fecha_ruta_sucursal = db.Column(db.DateTime, nullable=True)
    fecha_en_sucursal = db.Column(db.DateTime, nullable=True)
    fecha_entregado = db.Column(db.DateTime, nullable=True)
    
    # Relaciones
    sucursal_entrega = db.relationship('SucursalEntrega', backref='paquetes_asignados')

    def __repr__(self):
        return f'<Paquete {self.numero_seguimiento} - {self.warehouse_code}>'

class EstadoPaquete(db.Model):
    """Modelo para trazabilidad detallada de estados del paquete"""
    id = db.Column(db.Integer, primary_key=True)
    paquete_id = db.Column(db.Integer, db.ForeignKey('paquete.id'), nullable=False)
    estado = db.Column(db.String(50), nullable=False)
    fecha_estado = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    ubicacion = db.Column(db.String(100), nullable=True)
    descripcion = db.Column(db.Text, nullable=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=True)
    
    # Relaciones
    paquete = db.relationship('Paquete', backref='estados_trazabilidad')
    usuario = db.relationship('Usuario', backref='estados_registrados')
    
    def __repr__(self):
        return f'<EstadoPaquete {self.paquete_id} - {self.estado}>'

class ReciboCobro(db.Model):
    """Modelo inmutable para recibos de cobro con seguridad avanzada"""
    id = db.Column(db.Integer, primary_key=True)
    numero_recibo = db.Column(db.String(50), unique=True, nullable=False)
    paquete_id = db.Column(db.Integer, db.ForeignKey('paquete.id'), nullable=False)
    
    # Información de cobro
    metodo_pago = db.Column(db.String(20), nullable=False)  # efectivo, sinpe, transferencia, datafono
    numero_comprobante = db.Column(db.String(100), nullable=True)  # para métodos digitales
    monto_cobrado = db.Column(db.Float, nullable=False)
    
    # Información de entrega
    fecha_cobro = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    usuario_entrega_id = db.Column(db.Integer, db.ForeignKey('usuario.id'), nullable=False)
    ubicacion_entrega = db.Column(db.String(200), nullable=True)
    
    # Seguridad e inmutabilidad
    hash_seguridad = db.Column(db.String(256), nullable=False)  # SHA-256 para inmutabilidad
    activo = db.Column(db.Boolean, default=True, nullable=False)  # no se modifica, solo se desactiva
    fecha_creacion = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    
    # Información adicional
    notas_entrega = db.Column(db.Text, nullable=True)
    firma_digital = db.Column(db.Text, nullable=True)  # para futuras implementaciones
    
    # Relaciones
    paquete = db.relationship('Paquete', backref='recibos_cobro')
    usuario_entrega = db.relationship('Usuario', backref='recibos_generados')
    
    def generar_numero_recibo(self):
        """Genera un número de recibo único"""
        import uuid
        timestamp = datetime.utcnow().strftime('%Y%m%d%H%M%S')
        unique_id = str(uuid.uuid4())[:8].upper()
        return f"REC-{timestamp}-{unique_id}"
    
    def calcular_hash_seguridad(self):
        """Calcula hash SHA-256 para inmutabilidad"""
        import hashlib
        data = f"{self.numero_recibo}{self.paquete_id}{self.metodo_pago}{self.monto_cobrado}{self.fecha_cobro}{self.usuario_entrega_id}"
        return hashlib.sha256(data.encode()).hexdigest()
    
    def verificar_integridad(self):
        """Verifica la integridad del recibo"""
        return self.hash_seguridad == self.calcular_hash_seguridad()
    
    def __repr__(self):
        return f'<ReciboCobro {self.numero_recibo} - ${self.monto_cobrado}>'

class SucursalEntrega(db.Model):
    """Modelo para sucursales de entrega"""
    id = db.Column(db.Integer, primary_key=True)
    codigo_sucursal = db.Column(db.String(20), unique=True, nullable=False)
    nombre = db.Column(db.String(100), nullable=False)
    direccion = db.Column(db.Text, nullable=False)
    provincia = db.Column(db.String(50), nullable=False)
    canton = db.Column(db.String(50), nullable=False)
    distrito = db.Column(db.String(50), nullable=False)
    telefono = db.Column(db.String(20), nullable=True)
    email = db.Column(db.String(100), nullable=True)
    horario_atencion = db.Column(db.Text, nullable=True)
    activa = db.Column(db.Boolean, default=True, nullable=False)
    fecha_creacion = db.Column(db.DateTime, default=datetime.utcnow)
    
    # Relación con agentes de sucursal
    agentes = db.relationship('Usuario', backref='sucursal_asignada', 
                             foreign_keys='Usuario.sucursal_id')
    
    def __repr__(self):
        return f'<SucursalEntrega {self.codigo_sucursal} - {self.nombre}>'

# Rutas de autenticación
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        
        user = Usuario.query.filter_by(username=username, activo=True).first()
        
        if user and user.check_password(password):
            # Cerrar sesiones anteriores activas del mismo usuario
            sesiones_activas = SesionUsuario.query.filter_by(usuario_id=user.id, activa=True).all()
            for sesion_activa in sesiones_activas:
                sesion_activa.cerrar_sesion('forzado')
            
            # Crear nueva sesión
            nueva_sesion = SesionUsuario(
                usuario_id=user.id,
                ip_address=request.environ.get('HTTP_X_FORWARDED_FOR', request.environ.get('REMOTE_ADDR')),
                user_agent=request.headers.get('User-Agent')
            )
            db.session.add(nueva_sesion)
            db.session.commit()
            
            # Configurar sesión Flask
            session['user_id'] = user.id
            session['username'] = user.username
            session['rol'] = user.rol
            session['nombre_completo'] = f"{user.nombre} {user.apellido}"
            session['sesion_id'] = nueva_sesion.id
            session['ultimo_acceso'] = datetime.utcnow().timestamp()
            
            flash(f'¡Bienvenido {user.nombre}!', 'success')
            
            # Redirigir según el rol
            if user.rol == 'admin':
                return redirect(url_for('admin_dashboard'))
            elif user.rol == 'operador':
                return redirect(url_for('operador_dashboard'))
            elif user.rol == 'mensajero':
                return redirect(url_for('mensajero_dashboard'))
            else:  # cliente
                return redirect(url_for('cliente_dashboard'))
        else:
            flash('Usuario o contraseña incorrectos', 'error')
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    # Cerrar la sesión en la auditoría si existe
    if 'sesion_id' in session:
        sesion_actual = SesionUsuario.query.get(session['sesion_id'])
        if sesion_actual and sesion_actual.activa:
            sesion_actual.cerrar_sesion('manual')
    
    flash('Has cerrado sesión exitosamente', 'info')
    session.clear()
    return redirect(url_for('login'))

@app.route('/register', methods=['GET', 'POST'])
@role_required(['admin'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        email = request.form['email']
        password = request.form['password']
        nombre = request.form['nombre']
        apellido = request.form['apellido']
        rol = request.form['rol']
        
        # Verificar si el usuario ya existe
        if Usuario.query.filter_by(username=username).first():
            flash('El nombre de usuario ya existe', 'error')
            return render_template('register.html')
        
        if Usuario.query.filter_by(email=email).first():
            flash('El email ya está registrado', 'error')
            return render_template('register.html')
        
        # Crear nuevo usuario
        user = Usuario(
            username=username,
            email=email,
            nombre=nombre,
            apellido=apellido,
            rol=rol
        )
        user.set_password(password)
        
        try:
            db.session.add(user)
            db.session.commit()
            flash(f'Usuario {username} creado exitosamente', 'success')
            return redirect(url_for('listar_usuarios'))
        except Exception as e:
            flash('Error al crear usuario', 'error')
            db.session.rollback()
    
    return render_template('register.html')

# Dashboards por rol
@app.route('/admin')
@role_required(['admin'])
def admin_dashboard():
    # Estadísticas de usuarios
    total_usuarios = Usuario.query.count()
    usuarios_activos = Usuario.query.filter_by(activo=True).count()
    usuarios_por_rol = db.session.query(
        Usuario.rol, 
        db.func.count(Usuario.id)
    ).group_by(Usuario.rol).all()
    
    # Estadísticas de clientes
    total_clientes = Cliente.query.count()
    clientes_activos = Cliente.query.filter_by(activo=True).count()
    
    # Estadísticas de paquetes
    total_paquetes = Paquete.query.count()
    paquetes_por_estado = db.session.query(
        Paquete.estado, 
        db.func.count(Paquete.id)
    ).group_by(Paquete.estado).all()
    
    # Estadísticas financieras
    total_valor = db.session.query(db.func.sum(Paquete.precio_total)).scalar() or 0
    total_libras = db.session.query(db.func.sum(Paquete.peso_libras)).scalar() or 0
    
    # Estadísticas de lotes
    total_lotes = Lote.query.count()
    lotes_abiertos = Lote.query.filter_by(estado='abierto').count()
    lotes_cerrados = Lote.query.filter_by(estado='cerrado').count()
    lotes_por_tipo = db.session.query(
        Lote.tipo_lote, 
        db.func.count(Lote.id)
    ).group_by(Lote.tipo_lote).all()
    
    # Estadísticas de sesiones (últimos 30 días)
    fecha_limite = datetime.utcnow() - timedelta(days=30)
    sesiones_recientes = SesionUsuario.query.filter(
        SesionUsuario.fecha_inicio >= fecha_limite
    ).count()
    sesiones_activas = SesionUsuario.query.filter_by(activa=True).count()
    sesiones_por_tipo = db.session.query(
        SesionUsuario.tipo_cierre,
        db.func.count(SesionUsuario.id)
    ).filter(SesionUsuario.tipo_cierre.isnot(None)).group_by(SesionUsuario.tipo_cierre).all()
    
    # Estadísticas avanzadas del sistema de entrega y cobro
    total_recibos = ReciboCobro.query.filter_by(activo=True).count()
    monto_total_cobrado = db.session.query(db.func.sum(ReciboCobro.monto_cobrado)).filter_by(activo=True).scalar() or 0
    total_sucursales = SucursalEntrega.query.filter_by(activa=True).count()
    
    # Paquetes pendientes de entrega
    paquetes_pendientes_entrega = Paquete.query.filter(
        Paquete.estado.in_(['en_bodega', 'en_camino', 'en_sucursal'])
    ).count()
    
    # Pagos procesados hoy
    hoy = datetime.utcnow().date()
    pagos_hoy = ReciboCobro.query.filter(
        db.func.date(ReciboCobro.fecha_cobro) == hoy,
        ReciboCobro.activo == True
    ).count()
    
    # Estados de paquetes para gráficos
    estados_paquetes = db.session.query(
        Paquete.estado.label('estado'),
        db.func.count(Paquete.id).label('cantidad')
    ).group_by(Paquete.estado).all()
    
    # Métodos de pago
    pagos_efectivo = ReciboCobro.query.filter_by(metodo_pago='efectivo', activo=True).count()
    pagos_sinpe = ReciboCobro.query.filter_by(metodo_pago='sinpe', activo=True).count()
    pagos_transferencia = ReciboCobro.query.filter_by(metodo_pago='transferencia', activo=True).count()
    pagos_datafono = ReciboCobro.query.filter_by(metodo_pago='datafono', activo=True).count()
    
    # Usuarios por rol para gráficos
    usuarios_por_rol_detalle = []
    for rol, cantidad in usuarios_por_rol:
        usuarios_por_rol_detalle.append({
            'rol': rol,
            'cantidad': cantidad
        })
    
    # Actividad reciente
    paquetes_recientes = Paquete.query.order_by(Paquete.fecha_registro.desc()).limit(5).all()
    lotes_recientes = Lote.query.order_by(Lote.fecha_apertura.desc()).limit(5).all()
    sesiones_recientes_detalle = SesionUsuario.query.join(Usuario).order_by(
        SesionUsuario.fecha_inicio.desc()
    ).limit(5).all()
    
    return render_template('admin_dashboard.html',
                         # Usuarios
                         total_usuarios=total_usuarios,
                         usuarios_activos=usuarios_activos,
                         usuarios_por_rol=usuarios_por_rol_detalle,
                         # Clientes
                         total_clientes=total_clientes,
                         clientes_activos=clientes_activos,
                         # Paquetes
                         total_paquetes=total_paquetes,
                         paquetes_por_estado=paquetes_por_estado,
                         # Financiero
                         total_valor=total_valor,
                         total_libras=total_libras,
                         # Lotes
                         total_lotes=total_lotes,
                         lotes_abiertos=lotes_abiertos,
                         lotes_cerrados=lotes_cerrados,
                         lotes_por_tipo=lotes_por_tipo,
                         # Sesiones
                         sesiones_recientes=sesiones_recientes,
                         sesiones_activas=sesiones_activas,
                         sesiones_por_tipo=sesiones_por_tipo,
                         # Sistema avanzado - Estadísticas
                         total_recibos=total_recibos,
                         monto_total_cobrado=monto_total_cobrado,
                         total_sucursales=total_sucursales,
                         paquetes_pendientes_entrega=paquetes_pendientes_entrega,
                         pagos_hoy=pagos_hoy,
                         # Sistema avanzado - Gráficos
                         estados_paquetes=estados_paquetes,
                         pagos_efectivo=pagos_efectivo,
                         pagos_sinpe=pagos_sinpe,
                         pagos_transferencia=pagos_transferencia,
                         pagos_datafono=pagos_datafono,
                         # Actividad reciente
                         paquetes_recientes=paquetes_recientes,
                         lotes_recientes=lotes_recientes,
                         sesiones_recientes_detalle=sesiones_recientes_detalle)

@app.route('/operador')
@role_required(['admin', 'operador'])
def operador_dashboard():
    # Paquetes recientes
    paquetes_recientes = Paquete.query.order_by(Paquete.fecha_registro.desc()).limit(10).all()
    
    # Estadísticas de paquetes para el operador
    total_paquetes = Paquete.query.count()
    paquetes_pendientes = Paquete.query.filter(
        Paquete.estado.in_(['en_bodega', 'en_camino', 'en_sucursal'])
    ).count()
    paquetes_bodega = Paquete.query.filter_by(estado='en_bodega').count()
    paquetes_camino = Paquete.query.filter_by(estado='en_camino').count()
    paquetes_sucursal = Paquete.query.filter_by(estado='en_sucursal').count()
    
    # Entregas de hoy
    hoy = datetime.utcnow().date()
    entregas_hoy = ReciboCobro.query.filter(
        db.func.date(ReciboCobro.fecha_cobro) == hoy,
        ReciboCobro.activo == True
    ).count()
    
    # Paquetes listos para entrega (en bodega o en sucursal)
    paquetes_entrega = Paquete.query.filter(
        Paquete.estado.in_(['en_bodega', 'en_sucursal', 'en_camino', 'entregado'])
    ).order_by(Paquete.fecha_registro.desc()).limit(15).all()
    
    return render_template('operador_dashboard.html', 
                         # Paquetes
                         paquetes_recientes=paquetes_recientes,
                         paquetes_entrega=paquetes_entrega,
                         # Estadísticas
                         total_paquetes=total_paquetes,
                         paquetes_pendientes=paquetes_pendientes,
                         paquetes_bodega=paquetes_bodega,
                         paquetes_camino=paquetes_camino,
                         paquetes_sucursal=paquetes_sucursal,
                         entregas_hoy=entregas_hoy)

@app.route('/api/paquetes/estado/<numero_seguimiento>')
@login_required
def api_paquete_estado(numero_seguimiento):
    """API endpoint para obtener detalles de un paquete por número de seguimiento"""
    try:
        # Consulta con eager loading para evitar problemas de relaciones
        paquete = db.session.query(Paquete).options(
            db.joinedload(Paquete.cliente),
            db.joinedload(Paquete.lote)
        ).filter(Paquete.numero_seguimiento == numero_seguimiento).first()
        
        if not paquete:
            return jsonify({'error': 'Paquete no encontrado'}), 404
        
        # Verificar permisos básicos
        user_rol = session.get('rol', 'cliente')
        if user_rol == 'cliente' and paquete.cliente_id != session.get('cliente_id'):
            return jsonify({'error': 'No tiene permisos para ver este paquete'}), 403
        
        # Mapear estados
        estados_map = {
            'recibido': 'Recibido',
            'en_bodega': 'En Bodega', 
            'en_transito': 'En Tránsito',
            'en_camino': 'En Camino',
            'en_sucursal': 'En Sucursal',
            'entregado': 'Entregado'
        }
        
        # Obtener información del cliente de manera segura
        cliente_info = "No disponible"
        provincia_info = "No especificada"
        telefono_info = "No disponible"
        
        try:
            if paquete.cliente:
                cliente_info = f"{paquete.cliente.nombre} {paquete.cliente.apellidos}"
                provincia_info = paquete.cliente.provincia or "No especificada"
                telefono_info = paquete.cliente.telefono_principal or "No disponible"
        except Exception as e:
            print(f"Error obteniendo cliente: {e}")
        
        # Obtener información del lote de manera segura
        lote_info = None
        try:
            if paquete.lote:
                lote_info = paquete.lote.numero_guia
        except Exception as e:
            print(f"Error obteniendo lote: {e}")
        
        # Preparar respuesta con valores seguros
        response_data = {
            'numero_seguimiento': str(paquete.numero_seguimiento) if paquete.numero_seguimiento else 'No disponible',
            'codigo_warehouse': str(paquete.warehouse_code) if paquete.warehouse_code else 'No disponible',
            'estado': estados_map.get(paquete.estado, str(paquete.estado).title() if paquete.estado else 'Desconocido'),
            'descripcion': f"Paquete para {cliente_info}",
            'cliente': cliente_info,
            'peso_libras': float(paquete.peso_libras) if paquete.peso_libras is not None else 0.0,
            'tipo_libra': str(paquete.tipo_libra).title() if paquete.tipo_libra else 'Regular',
            'tipo_entrega': str(paquete.tipo_entrega).title() if paquete.tipo_entrega else 'Standard',
            'precio_total': float(paquete.precio_total) if paquete.precio_total is not None else 0.0,
            'fecha_registro': paquete.fecha_registro.strftime('%d/%m/%Y %H:%M') if paquete.fecha_registro else 'No disponible',
            'fecha_entrega': paquete.fecha_entrega.strftime('%d/%m/%Y %H:%M') if paquete.fecha_entrega else None,
            'lote_numero': lote_info,
            'provincia': provincia_info,
            'telefono': telefono_info
        }
        
        print(f"API Response for {numero_seguimiento}: {response_data}")  # Debug log
        return jsonify(response_data)
        
    except Exception as e:
        print(f"Error crítico en API paquete estado: {str(e)}")
        import traceback
        traceback.print_exc()
        
        # En caso de error crítico, intentar una consulta más simple
        try:
            paquete_simple = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first()
            if paquete_simple:
                return jsonify({
                    'numero_seguimiento': str(paquete_simple.numero_seguimiento),
                    'codigo_warehouse': str(paquete_simple.warehouse_code) if paquete_simple.warehouse_code else 'No disponible',
                    'estado': 'En Tránsito',
                    'descripcion': f"Paquete {numero_seguimiento}",
                    'cliente': 'Información no disponible',
                    'peso_libras': float(paquete_simple.peso_libras) if paquete_simple.peso_libras else 0.0,
                    'tipo_libra': 'Regular',
                    'tipo_entrega': 'Standard',
                    'precio_total': float(paquete_simple.precio_total) if paquete_simple.precio_total else 0.0,
                    'fecha_registro': paquete_simple.fecha_registro.strftime('%d/%m/%Y %H:%M') if paquete_simple.fecha_registro else 'No disponible',
                    'fecha_entrega': None,
                    'lote_numero': None,
                    'provincia': 'No disponible',
                    'telefono': 'No disponible'
                })
        except:
            pass
        
        return jsonify({'error': f'Error interno del servidor: {str(e)}'}), 500

@app.route('/api/entregar_paquete/<numero_seguimiento>', methods=['POST'])
@role_required(['admin', 'operador', 'mensajero', 'agente_sucursal'])
def api_entregar_paquete(numero_seguimiento):
    """API endpoint para procesar entrega rápida de un paquete"""
    try:
        paquete = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first()
        
        if not paquete:
            return jsonify({'error': 'Paquete no encontrado'}), 404
        
        if paquete.estado == 'entregado':
            return jsonify({'error': 'El paquete ya fue entregado'}), 400
        
        # Obtener datos del formulario
        data = request.get_json()
        metodo_pago = data.get('metodo_pago', 'efectivo')
        numero_comprobante = data.get('numero_comprobante', '')
        notas = data.get('notas', '')
        
        # Validar comprobante para métodos que lo requieren
        if metodo_pago in ['sinpe', 'transferencia', 'datafono'] and not numero_comprobante:
            return jsonify({'error': f'Se requiere número de comprobante para {metodo_pago}'}), 400
        
        # Actualizar estado del paquete
        paquete.estado = 'entregado'
        paquete.fecha_entrega = datetime.utcnow()
        
        # Agregar información de entrega en un campo de notas (versión simplificada)
        info_entrega = f"Entregado por usuario ID: {session['user_id']}\n"
        info_entrega += f"Método de pago: {metodo_pago}\n"
        if numero_comprobante:
            info_entrega += f"Comprobante: {numero_comprobante}\n"
        if notas:
            info_entrega += f"Notas: {notas}\n"
        info_entrega += f"Fecha: {datetime.utcnow().strftime('%d/%m/%Y %H:%M')}"
        
        # Si el modelo Paquete tiene un campo para notas de entrega, lo usamos
        if hasattr(paquete, 'notas_entrega'):
            paquete.notas_entrega = info_entrega
        
        db.session.commit()
        
        # Generar un número de recibo simple
        recibo_numero = f"REC-{datetime.utcnow().strftime('%Y%m%d')}-{paquete.id:04d}"
        
        return jsonify({
            'success': True,
            'message': 'Paquete entregado exitosamente',
            'numero_recibo': recibo_numero,
            'estado_paquete': 'entregado',
            'fecha_entrega': paquete.fecha_entrega.strftime('%d/%m/%Y %H:%M')
        })
        
    except Exception as e:
        db.session.rollback()
        print(f"Error en entrega de paquete: {str(e)}")
        return jsonify({'error': f'Error al procesar entrega: {str(e)}'}), 500

@app.route('/cliente')
@role_required(['cliente'])
def cliente_dashboard():
    user = Usuario.query.get(session['user_id'])
    if user.cliente_id:
        cliente = Cliente.query.get(user.cliente_id)
        mis_paquetes = Paquete.query.filter_by(cliente_id=user.cliente_id).all()
    else:
        cliente = None
        mis_paquetes = []
    
    return render_template('cliente_dashboard.html', cliente=cliente, mis_paquetes=mis_paquetes)

@app.route('/usuarios')
@role_required(['admin'])
def listar_usuarios():
    usuarios = Usuario.query.all()
    return render_template('usuarios.html', usuarios=usuarios)

@app.route('/sesiones')
@role_required(['admin'])
def historial_sesiones():
    """Ver historial de sesiones de usuarios (solo administradores)"""
    # Obtener filtros
    usuario_filtro = request.args.get('usuario', '')
    fecha_desde = request.args.get('fecha_desde', '')
    fecha_hasta = request.args.get('fecha_hasta', '')
    tipo_filtro = request.args.get('tipo', '')
    
    # Consulta base
    query = SesionUsuario.query.join(Usuario)
    
    # Aplicar filtros
    if usuario_filtro:
        query = query.filter(Usuario.username.contains(usuario_filtro))
    if fecha_desde:
        try:
            fecha_desde_obj = datetime.strptime(fecha_desde, '%Y-%m-%d')
            query = query.filter(SesionUsuario.fecha_inicio >= fecha_desde_obj)
        except ValueError:
            pass
    if fecha_hasta:
        try:
            fecha_hasta_obj = datetime.strptime(fecha_hasta, '%Y-%m-%d')
            query = query.filter(SesionUsuario.fecha_inicio <= fecha_hasta_obj)
        except ValueError:
            pass
    if tipo_filtro:
        query = query.filter(SesionUsuario.tipo_cierre == tipo_filtro)
    
    # Ordenar por fecha más reciente
    sesiones = query.order_by(SesionUsuario.fecha_inicio.desc()).limit(500).all()
    
    # Estadísticas
    total_sesiones = SesionUsuario.query.count()
    sesiones_activas = SesionUsuario.query.filter_by(activa=True).count()
    sesiones_por_tipo = db.session.query(
        SesionUsuario.tipo_cierre,
        db.func.count(SesionUsuario.id)
    ).filter(SesionUsuario.tipo_cierre.isnot(None)).group_by(SesionUsuario.tipo_cierre).all()
    
    # Usuarios únicos
    usuarios = Usuario.query.filter_by(activo=True).all()
    
    return render_template('historial_sesiones.html', 
                         sesiones=sesiones,
                         usuarios=usuarios,
                         total_sesiones=total_sesiones,
                         sesiones_activas=sesiones_activas,
                         sesiones_por_tipo=sesiones_por_tipo)

# Rutas principales
@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    user = Usuario.query.get(session['user_id'])
    if user.rol == 'admin':
        return redirect(url_for('admin_dashboard'))
    elif user.rol == 'operador':
        return redirect(url_for('operador_dashboard'))
    else:
        return redirect(url_for('cliente_dashboard'))

@app.route('/dashboard')
@login_required
def dashboard():
    # Página principal con estadísticas completas para todos los roles
    user = Usuario.query.get(session['user_id'])
    
    # Estadísticas de paquetes
    total_paquetes = Paquete.query.count()
    paquetes_recibidos = Paquete.query.filter_by(estado='recibido').count()
    paquetes_bodega = Paquete.query.filter_by(estado='en_bodega').count()
    paquetes_transito = Paquete.query.filter_by(estado='en_transito').count()
    paquetes_camino = Paquete.query.filter_by(estado='en_camino').count()
    paquetes_entregados = Paquete.query.filter_by(estado='entregado').count()
    
    # Estadísticas de lotes
    lotes_activos = Lote.query.filter_by(estado='abierto').count()
    lotes_recepcion = Lote.query.filter_by(tipo_lote='recepcion', estado='abierto').count()
    lotes_despacho = Lote.query.filter_by(tipo_lote='despacho', estado='abierto').count()
    
    # Para compatibilidad con el template anterior
    paquetes_procesamiento = paquetes_recibidos + paquetes_bodega + paquetes_transito
    paquetes_despachados = paquetes_camino + paquetes_entregados
    
    # Agregar rol del usuario a la sesión para el template
    session['user_role'] = user.rol
    
    return render_template('index.html', 
                         total_paquetes=total_paquetes,
                         paquetes_procesamiento=paquetes_procesamiento,
                         paquetes_despachados=paquetes_despachados,
                         lotes_activos=lotes_activos,
                         paquetes_recibidos=paquetes_recibidos,
                         paquetes_bodega=paquetes_bodega,
                         paquetes_transito=paquetes_transito,
                         paquetes_camino=paquetes_camino,
                         paquetes_entregados=paquetes_entregados,
                         lotes_recepcion=lotes_recepcion,
                         lotes_despacho=lotes_despacho,
                         user_role=user.rol,
                         user_name=user.nombre)

@app.route('/clientes')
@role_required(['admin', 'operador'])
def listar_clientes():
    clientes = Cliente.query.all()
    return render_template('clientes.html', clientes=clientes)

@app.route('/cliente/nuevo', methods=['GET', 'POST'])
@role_required(['admin', 'operador'])
def nuevo_cliente():
    if request.method == 'POST':
        try:
            # Validar formato de cédula
            cedula = request.form['cedula'].strip()
            if not Cliente.validar_cedula(cedula):
                flash('Formato de cédula inválido. Use el formato: 1-1777-2569', 'error')
                return render_template('nuevo_cliente.html')
            
            # Verificar que la cédula no exista
            if Cliente.query.filter_by(cedula=cedula).first():
                flash('Ya existe un cliente con esta cédula', 'error')
                return render_template('nuevo_cliente.html')
            
            # Verificar que el email no exista
            email = request.form['email'].strip().lower()
            if Cliente.query.filter_by(email=email).first():
                flash('Ya existe un cliente con este email', 'error')
                return render_template('nuevo_cliente.html')
            
            # Crear el cliente con todos los nuevos campos
            cliente = Cliente(
                nombre=request.form['nombre'].strip(),
                apellidos=request.form['apellidos'].strip(),
                cedula=cedula,
                telefono_principal=request.form['telefono_principal'].strip(),
                telefono_secundario=request.form.get('telefono_secundario', '').strip() or None,
                email=email,
                provincia=request.form['provincia'],
                canton=request.form['canton'],
                distrito=request.form['distrito'],
                direccion_exacta=request.form['direccion_exacta'].strip(),
                tipo_entrega=request.form['tipo_entrega']
            )
            
            db.session.add(cliente)
            db.session.commit()
            
            flash(f'Cliente registrado exitosamente - Código: {cliente.codigo_cliente}', 'success')
            return redirect(url_for('listar_clientes'))
            
        except Exception as e:
            flash(f'Error al registrar cliente: {str(e)}', 'error')
            db.session.rollback()
    
    return render_template('nuevo_cliente.html')

@app.route('/paquetes')
@login_required
@role_required(['admin', 'operador', 'mensajero', 'agente_sucursal'])
def listar_paquetes():
    """Listar todos los paquetes procesados"""
    try:
        # Obtener parámetros de filtrado
        estado = request.args.get('estado')
        desde = request.args.get('desde')
        hasta = request.args.get('hasta')
        tracking = request.args.get('tracking')
        lote_filtro = request.args.get('lote')
        cliente_filtro = request.args.get('cliente')
        
        # Construir consulta base
        query = Paquete.query.join(Cliente).order_by(Paquete.fecha_registro.desc())
        
        # Aplicar filtros
        if estado and estado != 'todos':
            query = query.filter(Paquete.estado == estado)
            
        if desde:
            try:
                desde_date = datetime.strptime(desde, '%Y-%m-%d')
                query = query.filter(Paquete.fecha_registro >= desde_date)
            except ValueError:
                pass
                
        if hasta:
            try:
                hasta_date = datetime.strptime(hasta + ' 23:59:59', '%Y-%m-%d %H:%M:%S')
                query = query.filter(Paquete.fecha_registro <= hasta_date)
            except ValueError:
                pass
                
        if tracking:
            query = query.filter(Paquete.numero_seguimiento.ilike(f'%{tracking}%'))
            
        if lote_filtro:
            query = query.filter(Paquete.lote_id == lote_filtro)
            
        if cliente_filtro:
            query = query.join(Cliente).filter(
                (Cliente.nombre.ilike(f'%{cliente_filtro}%')) | 
                (Cliente.apellidos.ilike(f'%{cliente_filtro}%')) |
                (Cliente.cedula.ilike(f'%{cliente_filtro}%'))
            )
        
        # Ejecutar consulta
        paquetes = query.all()
        
        # Obtener lista de estados únicos para el filtro
        estados = [estado[0] for estado in db.session.query(Paquete.estado).distinct().all()]
        
        # Obtener lotes para el filtro
        lotes = Lote.query.order_by(Lote.fecha_apertura.desc()).all()
        
        # Calcular estadísticas
        total_paquetes = len(paquetes)
        total_libras = sum(p.peso_libras for p in paquetes if p.peso_libras)
        total_precio = sum(p.precio_total for p in paquetes if p.precio_total)
        
        # Contar paquetes por estado
        paquetes_por_estado = db.session.query(
            Paquete.estado, 
            db.func.count(Paquete.id)
        ).group_by(Paquete.estado).all()
        
        return render_template('paquetes.html', 
                            paquetes=paquetes, 
                            estados=estados,
                            estado_actual=estado,
                            desde=desde,
                            hasta=hasta,
                            tracking=tracking,
                            lote_actual=lote_filtro,
                            cliente_busqueda=cliente_filtro,
                            lotes=lotes,
                            total_paquetes=total_paquetes,
                            total_libras=total_libras,
                            total_precio=total_precio,
                            paquetes_por_estado=paquetes_por_estado)
    except Exception as e:
        flash(f'Error al cargar los paquetes: {str(e)}', 'error')
        return render_template('paquetes.html', paquetes=[], estados=[])

@app.route('/admin/paquete/actualizar_estado/<int:paquete_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def actualizar_estado_paquete(paquete_id):
    """Actualizar el estado de un paquete (solo administradores)"""
    paquete = Paquete.query.get_or_404(paquete_id)
    
    # Estados posibles del paquete
    estados_posibles = [
        'recibido_miami',
        'en_proceso_miami',
        'en_transito',
        'en_centro_distribucion',
        'en_ruta_sucursal',
        'en_sucursal',
        'entregado',
        'devuelto',
        'retirado',
        'en_espera',
        'cancelado'
    ]
    
    if request.method == 'POST':
        try:
            nuevo_estado = request.form.get('nuevo_estado')
            notas = request.form.get('notas', '').strip()
            
            if not nuevo_estado or nuevo_estado not in estados_posibles:
                flash('Estado no válido', 'error')
                return redirect(url_for('actualizar_estado_paquete', paquete_id=paquete_id))
            
            # Guardar estado anterior para el historial
            estado_anterior = paquete.estado
            
            # Actualizar estado del paquete
            paquete.estado = nuevo_estado
            
            # Actualizar fechas específicas según el estado
            ahora = datetime.utcnow()
            if nuevo_estado == 'recibido_miami':
                paquete.fecha_recibido_miami = ahora
            elif nuevo_estado == 'en_proceso_miami':
                paquete.fecha_procesado_miami = ahora
            elif nuevo_estado == 'en_transito':
                paquete.fecha_transito_cr = ahora
            elif nuevo_estado == 'en_centro_distribucion':
                paquete.fecha_centro_distribucion = ahora
            elif nuevo_estado == 'en_ruta_sucursal':
                paquete.fecha_ruta_sucursal = ahora
            elif nuevo_estado == 'en_sucursal':
                paquete.fecha_en_sucursal = ahora
            elif nuevo_estado == 'entregado':
                paquete.fecha_entrega = ahora
            
            # Registrar el cambio de estado en el historial
            estado = EstadoPaquete(
                paquete_id=paquete.id,
                estado=nuevo_estado,
                ubicacion='Sistema',
                descripcion=f"Cambio de estado manual: {estado_anterior} → {nuevo_estado}. {notas}",
                usuario_id=session['user_id']
            )
            db.session.add(estado)
            db.session.commit()
            
            flash(f'Estado del paquete {paquete.numero_seguimiento} actualizado correctamente a {nuevo_estado}', 'success')
            return redirect(url_for('listar_paquetes'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error al actualizar el estado del paquete: {str(e)}', 'error')
    
    return render_template('admin/actualizar_estado_paquete.html',
                         paquete=paquete,
                         estados_posibles=estados_posibles)


@app.route('/paquete/editar/<int:paquete_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def editar_paquete(paquete_id):
    """Editar un paquete existente (solo administradores)"""
    paquete = Paquete.query.get_or_404(paquete_id)
    
    if request.method == 'POST':
        try:
            # Guardar datos anteriores para auditoría
            datos_anterior = {
                'descripcion': paquete.descripcion,
                'peso_libras': paquete.peso_libras,
                'precio_total': paquete.precio_total,
                'cliente_direccion': paquete.cliente_direccion,
                'cliente_telefono': paquete.cliente_telefono,
                'cliente_provincia': paquete.cliente_provincia,
                'dimensiones': paquete.dimensiones,
                'notas': paquete.notas
            }
            
            # Actualizar datos del paquete
            paquete.descripcion = request.form.get('descripcion', '').strip()
            paquete.peso_libras = float(request.form.get('peso_libras', 0))
            paquete.precio_total = float(request.form.get('precio_total', 0))
            paquete.cliente_direccion = request.form.get('cliente_direccion', '').strip()
            paquete.cliente_telefono = request.form.get('cliente_telefono', '').strip()
            paquete.cliente_provincia = request.form.get('cliente_provincia', '').strip()
            paquete.dimensiones = request.form.get('dimensiones', '').strip()
            paquete.notas = request.form.get('notas', '').strip()
            
            # Registrar la modificación en el historial
            historial = f"Paquete modificado por {session['username']}. Cambios: "
            cambios = []
            
            for campo, valor_anterior in datos_anterior.items():
                nuevo_valor = getattr(paquete, campo)
                if str(valor_anterior) != str(nuevo_valor):
                    cambios.append(f"{campo}: '{valor_anterior}' -> '{nuevo_valor}'")
            
            if cambios:
                historial += "; ".join(cambios)
                
                # Registrar en el historial de estados
                estado = EstadoPaquete(
                    paquete_id=paquete.id,
                    estado=paquete.estado,
                    ubicacion='Sistema',
                    descripcion=historial,
                    usuario_id=session['user_id']
                )
                db.session.add(estado)
            
            db.session.commit()
            flash('Paquete actualizado correctamente', 'success')
            return redirect(url_for('listar_paquetes'))
            
        except Exception as e:
            db.session.rollback()
            flash(f'Error al actualizar el paquete: {str(e)}', 'error')
    
    # Obtener lista de provincias para el formulario
    provincias = sorted(COSTA_RICA_DIVISIONES.keys())
    
    # Obtener cantones para la provincia actual del paquete
    cantones = []
    if paquete.cliente_provincia and paquete.cliente_provincia in COSTA_RICA_DIVISIONES:
        cantones = list(COSTA_RICA_DIVISIONES[paquete.cliente_provincia].keys())
    
    return render_template('editar_paquete.html', 
                         paquete=paquete,
                         provincias=provincias,
                         cantones=cantones)



@app.route('/recepcion-paquetes', methods=['GET', 'POST'])
@role_required(['admin', 'operador'])
def recepcion_paquetes():
    if request.method == 'POST':
        try:
            # Obtener el número de tracking ingresado manualmente
            numero_seguimiento = request.form['numero_seguimiento'].strip().upper()
            if not numero_seguimiento:
                return jsonify({'success': False, 'message': 'Número de tracking es requerido'})
            
            # Verificar que el tracking no exista ya
            paquete_existente = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first()
            if paquete_existente:
                return jsonify({
                    'success': False, 
                    'message': f'⚠️ ADVERTENCIA: El tracking {numero_seguimiento} ya existe en el sistema',
                    'details': f'Registrado el {paquete_existente.fecha_registro.strftime("%d/%m/%Y %H:%M")} en lote {paquete_existente.lote.numero_lote if paquete_existente.lote else "Sin lote"}'
                })
            
            # Verificar que existe un lote de recepción abierto
            lote_abierto = Lote.query.filter_by(tipo_lote='recepcion', estado='abierto').first()
            if not lote_abierto:
                return jsonify({
                    'success': False, 
                    'message': '⚠️ No hay lote de recepción abierto. Debe crear un lote antes de procesar paquetes.',
                    'action': 'create_batch'
                })
            
            # Generar código warehouse único
            warehouse_code = f"WH-{str(uuid.uuid4())[:10].upper()}"
            
            # Obtener datos del formulario
            cliente_id = int(request.form['cliente_id'])
            peso_libras = float(request.form['peso_libras'])
            tipo_libra = request.form.get('tipo_libra', 'regular')
            
            # Obtener información del cliente para usar su tipo de entrega preferido
            cliente = Cliente.query.get(cliente_id)
            if not cliente:
                return jsonify({'success': False, 'message': 'Cliente no encontrado'})
            
            # Usar el tipo de entrega del cliente (domicilio o sucursal)
            tipo_entrega = cliente.tipo_entrega
            
            # Calcular precio automáticamente
            precio_por_libra = 7.5 if tipo_libra == 'salud' else 7.0
            precio_total = peso_libras * precio_por_libra
            
            # Crear el paquete con todos los nuevos campos
            paquete = Paquete(
                numero_seguimiento=numero_seguimiento,
                warehouse_code=warehouse_code,
                descripcion=request.form.get('descripcion', f'Paquete para {cliente.nombre} {cliente.apellidos}'),
                peso_libras=peso_libras,
                tipo_libra=tipo_libra,
                tipo_entrega=tipo_entrega,
                precio_total=precio_total,
                
                # Información autocompletada del cliente (usando nuevos campos)
                cliente_direccion=cliente.direccion_completa,
                cliente_telefono=cliente.telefono_principal,
                cliente_provincia=cliente.provincia,
                
                # Campos opcionales/compatibilidad
                dimensiones=request.form.get('dimensiones', ''),
                origen=request.form.get('origen', 'Recepción'),
                destino=cliente.direccion_completa,
                cliente_id=cliente_id,
                lote_id=lote_abierto.id,  # Asociar al lote de recepción
                notas=request.form.get('notas', '')
            )
            
            db.session.add(paquete)
            db.session.commit()
            
            # Actualizar totales del lote
            lote_abierto.actualizar_totales()
            
            # Respuesta JSON para manejo ágil en frontend
            return jsonify({
                'success': True, 
                'message': f'Paquete {numero_seguimiento} registrado exitosamente en lote {lote_abierto.numero_lote}',
                'paquete_id': paquete.id,
                'tracking': numero_seguimiento,
                'warehouse': warehouse_code,
                'cliente': f'{cliente.nombre} {cliente.apellidos}',
                'precio': f'${precio_total:.2f}',
                'lote': {
                    'numero': lote_abierto.numero_lote,
                    'total_paquetes': lote_abierto.total_paquetes,
                    'total_libras': f'{lote_abierto.total_libras:.2f}',
                    'total_precio': f'${lote_abierto.total_precio:.2f}'
                }
            })
            
        except ValueError as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': 'Error en los datos: Verifica el peso y otros campos numéricos'})
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': f'Error al registrar paquete: {str(e)}'})
    
    # GET request - mostrar formulario de recepción
    clientes = Cliente.query.filter_by(activo=True).order_by(Cliente.nombre, Cliente.apellidos).all()
    
    # Obtener lote de recepción abierto actual
    lote_actual = Lote.query.filter_by(tipo_lote='recepcion', estado='abierto').first()
    
    return render_template('recepcion_paquetes.html', clientes=clientes, lote_actual=lote_actual)

@app.route('/generar_etiqueta/<int:paquete_id>')
@role_required(['admin', 'operador'])
def generar_etiqueta(paquete_id):
    paquete = Paquete.query.get_or_404(paquete_id)
    cliente = Cliente.query.get(paquete.cliente_id)
    return render_template('etiqueta_paquete.html', paquete=paquete, cliente=cliente)

@app.route('/api/cliente/<int:cliente_id>')
@role_required(['admin', 'operador'])
def obtener_cliente_api(cliente_id):
    """API para obtener información del cliente para autocompletar en recepción"""
    cliente = Cliente.query.get_or_404(cliente_id)
    return {
        'id': cliente.id,
        'codigo_cliente': cliente.codigo_cliente,
        'nombre': cliente.nombre,
        'apellidos': cliente.apellidos,
        'cedula': cliente.cedula,
        'telefono_principal': cliente.telefono_principal,
        'telefono_secundario': cliente.telefono_secundario,
        'email': cliente.email,
        'provincia': cliente.provincia,
        'canton': cliente.canton,
        'distrito': cliente.distrito,
        'direccion_exacta': cliente.direccion_exacta,
        'direccion_completa': cliente.direccion_completa,
        'tipo_entrega': cliente.tipo_entrega,
        # Campos de compatibilidad
        'apellido': cliente.apellido,
        'direccion': cliente.direccion,
        'telefono': cliente.telefono
    }

@app.route('/lotes')
@role_required(['admin', 'operador'])
def listar_lotes():
    """Listar todos los lotes"""
    lotes = Lote.query.order_by(Lote.fecha_apertura.desc()).all()
    
    # Calcular estadísticas
    total_lotes = len(lotes)
    lotes_abiertos = len([l for l in lotes if l.estado == 'abierto'])
    total_paquetes = sum(l.total_paquetes for l in lotes)
    total_precio = sum(l.total_precio for l in lotes)
    
    return render_template('lotes.html', 
                         lotes=lotes,
                         total_lotes=total_lotes,
                         lotes_abiertos=lotes_abiertos,
                         total_paquetes=total_paquetes,
                         total_precio=total_precio)

@app.route('/lote/<int:lote_id>')
@role_required(['admin', 'operador'])
def ver_lote(lote_id):
    """Ver detalles de un lote específico"""
    lote = Lote.query.get_or_404(lote_id)
    paquetes = Paquete.query.filter_by(lote_id=lote_id).all()
    return render_template('detalle_lote.html', lote=lote, paquetes=paquetes)

@app.route('/lote/nuevo', methods=['GET', 'POST'])
@role_required(['admin', 'operador'])
def nuevo_lote():
    """Crear un nuevo lote"""
    if request.method == 'POST':
        try:
            tipo_lote = request.form['tipo_lote']
            numero_guia = request.form['numero_guia'].strip()
            notas = request.form.get('notas', '')
            
            # Validar que se ingresó número de guía
            if not numero_guia:
                flash('El número de guía es obligatorio', 'error')
                return render_template('nuevo_lote.html')
            
            # Verificar que no hay otro lote del mismo tipo abierto
            lote_existente = Lote.query.filter_by(tipo_lote=tipo_lote, estado='abierto').first()
            if lote_existente:
                flash(f'Ya existe un lote de {tipo_lote} abierto: {lote_existente.numero_lote} (Guía: {lote_existente.numero_guia})', 'warning')
                return redirect(url_for('listar_lotes'))
            
            lote = Lote(
                tipo_lote=tipo_lote,
                numero_guia=numero_guia,
                usuario_apertura_id=session['user_id'],
                notas=notas
            )
            
            db.session.add(lote)
            db.session.commit()
            
            flash(f'Lote {lote.numero_lote} creado exitosamente. Guía: {lote.numero_guia}', 'success')
            return redirect(url_for('recepcion_paquetes'))
            
        except Exception as e:
            flash(f'Error al crear lote: {str(e)}', 'error')
            db.session.rollback()
    
    return render_template('nuevo_lote.html')

@app.route('/lote/<int:lote_id>/cerrar', methods=['POST'])
@role_required(['admin', 'operador'])
def cerrar_lote(lote_id):
    """Cerrar un lote"""
    try:
        lote = Lote.query.get_or_404(lote_id)
        
        if lote.estado == 'cerrado':
            return jsonify({'success': False, 'message': 'El lote ya está cerrado'})
        
        # Actualizar totales finales
        lote.actualizar_totales()
        
        # Cerrar el lote
        lote.estado = 'cerrado'
        lote.fecha_cierre = datetime.utcnow()
        lote.usuario_cierre_id = session['user_id']
        
        db.session.commit()
        
        return jsonify({
            'success': True, 
            'message': f'Lote {lote.numero_lote} cerrado exitosamente',
            'totales': {
                'paquetes': lote.total_paquetes,
                'libras': f'{lote.total_libras:.2f}',
                'precio': f'${lote.total_precio:.2f}'
            }
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error al cerrar lote: {str(e)}'})

@app.route('/lote/<int:lote_id>/reporte-pdf')
@role_required(['admin', 'operador'])
def generar_reporte_lote_pdf(lote_id):
    """Generar reporte PDF de un lote"""
    lote = Lote.query.get_or_404(lote_id)
    paquetes = Paquete.query.filter_by(lote_id=lote_id).all()
    now = datetime.now()
    
    return render_template('reporte_lote_pdf.html', lote=lote, paquetes=paquetes, now=now)

@app.route('/lote/<int:lote_id>/editar', methods=['GET', 'POST'])
@role_required(['admin'])  # Solo administradores pueden editar lotes cerrados
def editar_lote(lote_id):
    """Editar un lote (solo administradores)"""
    lote = Lote.query.get_or_404(lote_id)
    
    if request.method == 'POST':
        try:
            lote.notas = request.form.get('notas', '')
            
            # Si es admin, puede reabrir lotes cerrados
            if request.form.get('reabrir') == 'true' and lote.estado == 'cerrado':
                lote.estado = 'abierto'
                lote.fecha_cierre = None
                lote.usuario_cierre_id = None
            
            db.session.commit()
            flash('Lote actualizado exitosamente', 'success')
            return redirect(url_for('ver_lote', lote_id=lote.id))
            
        except Exception as e:
            flash(f'Error al actualizar lote: {str(e)}', 'error')
            db.session.rollback()
    
    return render_template('editar_lote.html', lote=lote)

@app.route('/api/lote-actual')
@role_required(['admin', 'operador'])
def obtener_lote_actual():
    """API para obtener información del lote de recepción actual"""
    lote = Lote.query.filter_by(tipo_lote='recepcion', estado='abierto').first()
    if lote:
        return jsonify({
            'existe': True,
            'numero': lote.numero_lote,
            'total_paquetes': lote.total_paquetes,
            'total_libras': f'{lote.total_libras:.2f}',
            'total_precio': f'${lote.total_precio:.2f}',
            'fecha_apertura': lote.fecha_apertura.strftime('%d/%m/%Y %H:%M')
        })
    else:
        return jsonify({'existe': False})

@app.route('/api/provincias')
def obtener_provincias():
    """API para obtener todas las provincias de Costa Rica"""
    return jsonify(list(COSTA_RICA_DIVISIONES.keys()))

@app.route('/api/cantones/<provincia>')
def obtener_cantones(provincia):
    """API para obtener cantones de una provincia específica"""
    if provincia in COSTA_RICA_DIVISIONES:
        return jsonify(list(COSTA_RICA_DIVISIONES[provincia].keys()))
    return jsonify([])

@app.route('/api/distritos/<provincia>/<canton>')
def obtener_distritos(provincia, canton):
    """API para obtener distritos de un cantón específico"""
    if provincia in COSTA_RICA_DIVISIONES and canton in COSTA_RICA_DIVISIONES[provincia]:
        return jsonify(COSTA_RICA_DIVISIONES[provincia][canton])
    return jsonify([])

@app.route('/paquete/<int:id>/procesar', methods=['POST'])
@role_required(['admin', 'operador'])
def procesar_paquete(id):
    paquete = Paquete.query.get_or_404(id)
    paquete.estado = 'EN_PROCESAMIENTO'
    # Campo fecha_procesamiento no existe en el modelo actual
    
    try:
        db.session.commit()
        flash(f'Paquete {paquete.numero_seguimiento} en procesamiento', 'success')
    except Exception as e:
        flash('Error al procesar paquete', 'error')
        db.session.rollback()
    
    return redirect(url_for('listar_paquetes'))

@app.route('/paquete/<int:id>/despachar', methods=['POST'])
@role_required(['admin', 'operador'])
def despachar_paquete(id):
    paquete = Paquete.query.get_or_404(id)
    paquete.estado = 'DESPACHADO'
    paquete.fecha_entrega = datetime.utcnow()
    
    try:
        db.session.commit()
        flash(f'Paquete {paquete.numero_seguimiento} despachado exitosamente', 'success')
    except Exception as e:
        flash('Error al despachar paquete', 'error')
        db.session.rollback()
    
    return redirect(url_for('listar_paquetes'))

@app.route('/api/paquetes/estado/<numero_seguimiento>')
def consultar_estado(numero_seguimiento):
    paquete = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first()
    if paquete:
        return jsonify({
            'numero_seguimiento': paquete.numero_seguimiento,
            'estado': paquete.estado,
            'descripcion': paquete.descripcion,
            'cliente': f"{paquete.cliente.nombre} {paquete.cliente.apellido}",
            'fecha_recepcion': paquete.fecha_registro.strftime('%d/%m/%Y %H:%M'),
            'fecha_procesamiento': None,  # Campo no existe en modelo actual
            'fecha_despacho': paquete.fecha_entrega.strftime('%d/%m/%Y %H:%M') if paquete.fecha_entrega else None
        })
    else:
        return jsonify({'error': 'Paquete no encontrado'}), 404

def crear_usuarios_demo():
    """Crear usuarios de demostración si no existen"""
    if Usuario.query.count() == 0:
        # Usuario Admin
        admin = Usuario(
            username='admin',
            email='admin@paqueteria.com',
            nombre='Administrador',
            apellido='Sistema',
            rol='admin'
        )
        admin.set_password('admin123')
        
        # Usuario Operador
        operador = Usuario(
            username='operador',
            email='operador@paqueteria.com',
            nombre='Juan',
            apellido='Operador',
            rol='operador'
        )
        operador.set_password('oper123')
        
        # Usuario cliente de ejemplo
        cliente = Usuario(
            username='cliente',
            email='cliente@ejemplo.com',
            nombre='Carlos',
            apellido='Cliente',
            rol='cliente'
        )
        cliente.set_password('cliente123')
        
        # Usuario mensajero de ejemplo
        mensajero = Usuario(
            username='mensajero',
            email='mensajero@ejemplo.com',
            nombre='Miguel',
            apellido='Mensajero',
            rol='mensajero'
        )
        mensajero.set_password('mens123')
        
        try:
            db.session.add_all([admin, operador, cliente, mensajero])
            db.session.commit()
            print("Usuarios de demostracion creados exitosamente")
            print("Admin: admin / admin123")
            print("Operador: operador / oper123") 
            print("Cliente: cliente / cliente123")
            print("Mensajero: mensajero / mens123")
        except Exception as e:
            print(f"Error al crear usuarios de demostracion: {e}")
            db.session.rollback()

def inicializar_base_datos():
    """Inicializa la base de datos, recreándola si es necesario para nuevos campos"""
    try:
        # Intentar hacer una consulta simple para verificar la estructura
        with app.app_context():
            # Verificar si existen las nuevas columnas en la tabla Lote
            inspector = inspect(db.engine)
            lote_columns = [col['name'] for col in inspector.get_columns('lote')]
            
            if 'numero_guia' not in lote_columns:
                db.engine.execute('ALTER TABLE lote ADD COLUMN numero_guia VARCHAR(100)')
            if 'total_paquetes' not in lote_columns:
                db.engine.execute('ALTER TABLE lote ADD COLUMN total_paquetes INTEGER DEFAULT 0')
            if 'total_libras' not in lote_columns:
                db.engine.execute('ALTER TABLE lote ADD COLUMN total_libras REAL DEFAULT 0.0')
            if 'total_precio' not in lote_columns:
                db.engine.execute('ALTER TABLE lote ADD COLUMN total_precio REAL DEFAULT 0.0')
            
            # Verificar columnas de Paquete
            paquete_columns = [col['name'] for col in inspector.get_columns('paquete')]
            if 'warehouse_code' not in paquete_columns:
                db.engine.execute('ALTER TABLE paquete ADD COLUMN warehouse_code VARCHAR(100)')
            if 'lote_id' not in paquete_columns:
                db.engine.execute('ALTER TABLE paquete ADD COLUMN lote_id INTEGER')
            
            # Verificar columnas de Cliente
            cliente_columns = [col['name'] for col in inspector.get_columns('cliente')]
            if 'codigo_cliente' not in cliente_columns:
                db.engine.execute('ALTER TABLE cliente ADD COLUMN codigo_cliente VARCHAR(100)')
            if 'cedula' not in cliente_columns:
                db.engine.execute('ALTER TABLE cliente ADD COLUMN cedula VARCHAR(100)')
            if 'apellidos' not in cliente_columns:
                db.engine.execute('ALTER TABLE cliente ADD COLUMN apellidos VARCHAR(100)')
            
            # Verificar tabla de SesionUsuario (auditoría)
            try:
                # Verificar columnas de SesionUsuario
                db.session.execute(db.text("SELECT usuario_id, fecha_inicio, tipo_cierre FROM sesion_usuario LIMIT 1"))
                print("Base de datos ya tiene la estructura actualizada con auditoria de sesiones")
            except Exception as e:
                print("Agregando tabla de auditoria de sesiones...")
                try:
                    # Crear solo la tabla de sesiones si no existe
                    db.create_all()
                    print("Tabla de auditoria de sesiones creada")
                except Exception as create_error:
                    print(f"Error al crear tabla de sesiones: {create_error}")
            
            # Verificar tabla de Lote
            try:
                # Verificar columnas de Lote
                db.session.execute(db.text("SELECT numero_lote, tipo_lote, estado FROM lote LIMIT 1"))
                print("Base de datos ya tiene la estructura actualizada con sistema de lotes")
                return
            except Exception as e:
                print("Detectada estructura antigua de base de datos")
                print(f"Error especifico: {str(e)}")
                print("Eliminando base de datos antigua...")
                
                # Eliminar todas las tablas y recrearlas
                db.drop_all()
                print("Base de datos antigua eliminada")
                
                # Crear todas las tablas con la nueva estructura
                db.create_all()
                print("Nueva estructura de base de datos creada (incluyendo auditoria de sesiones)")
                
                # Crear usuarios de demostración
                crear_usuarios_demo()
                
                # Crear algunos clientes de ejemplo con nuevos campos
                crear_datos_ejemplo_cr()
                
    except Exception as e:
        print(f"Error al inicializar base de datos: {e}")
        # Si hay cualquier error, recrear completamente
        try:
            db.drop_all()
            db.create_all()
            crear_usuarios_demo()
            crear_datos_ejemplo_cr()
            print("Base de datos recreada completamente")
        except Exception as e2:
            print(f"Error critico al recrear base de datos: {e2}")

def crear_datos_ejemplo():
    """Crear algunos clientes de ejemplo para pruebas (función antigua mantenida para compatibilidad)"""
    try:
        # Verificar si ya existen clientes
        if Cliente.query.count() > 0:
            print("✅ Clientes de ejemplo ya existen")
            return
            
        clientes_ejemplo = [
            Cliente(
                nombre='Juan',
                apellido='Pérez',
                email='juan.perez@email.com',
                telefono='809-555-0001',
                direccion='Calle Principal #123, Santo Domingo, República Dominicana'
            ),
            Cliente(
                nombre='María',
                apellido='González',
                email='maria.gonzalez@email.com',
                telefono='809-555-0002',
                direccion='Av. Independencia #456, Santiago, República Dominicana'
            ),
            Cliente(
                nombre='Carlos',
                apellido='Rodríguez',
                email='carlos.rodriguez@email.com',
                telefono='809-555-0003',
                direccion='Calle Duarte #789, La Vega, República Dominicana'
            )
        ]
        
        db.session.add_all(clientes_ejemplo)
        db.session.commit()
        print("✅ Clientes de ejemplo creados exitosamente")
        
    except Exception as e:
        print(f"❌ Error al crear clientes de ejemplo: {e}")
        db.session.rollback()

def crear_datos_ejemplo_cr():
    """Crear clientes de ejemplo para Costa Rica con todos los nuevos campos"""
    try:
        # Verificar si ya existen clientes
        if Cliente.query.count() > 0:
            print("✅ Clientes de ejemplo ya existen")
            return
            
        clientes_ejemplo_cr = [
            Cliente(
                nombre='Juan Carlos',
                apellidos='Pérez González',
                cedula='1-1234-5678',
                telefono_principal='8888-1234',
                telefono_secundario='2222-5678',
                email='juan.perez@email.com',
                provincia='San José',
                canton='San José',
                distrito='Carmen',
                direccion_exacta='Del Banco Nacional, 200 metros norte y 100 metros este, casa blanca con portón azul',
                tipo_entrega='domicilio'
            ),
            Cliente(
                nombre='María Elena',
                apellidos='González Rodríguez',
                cedula='2-5678-9012',
                telefono_principal='8777-5678',
                telefono_secundario=None,
                email='maria.gonzalez@email.com',
                provincia='Alajuela',
                canton='Alajuela',
                distrito='Alajuela',
                direccion_exacta='Frente al Parque Central, edificio verde de 3 pisos, apartamento 2B',
                tipo_entrega='sucursal'
            ),
            Cliente(
                nombre='Carlos Alberto',
                apellidos='Rodríguez Jiménez',
                cedula='1-9876-5432',
                telefono_principal='8666-9876',
                telefono_secundario='2444-1234',
                email='carlos.rodriguez@email.com',
                provincia='Cartago',
                canton='Cartago',
                distrito='Oriental',
                direccion_exacta='De la Iglesia de Cartago, 300 metros sur, casa esquinera color amarillo',
                tipo_entrega='domicilio'
            ),
            Cliente(
                nombre='Ana Sofía',
                apellidos='Vargas Morales',
                cedula='3-1111-2222',
                telefono_principal='8555-1111',
                telefono_secundario=None,
                email='ana.vargas@email.com',
                provincia='Heredia',
                canton='Heredia',
                distrito='Heredia',
                direccion_exacta='Del Mall Paseo de las Flores, 500 metros oeste, condominio Los Robles, casa 15',
                tipo_entrega='domicilio'
            ),
            Cliente(
                nombre='Luis Fernando',
                apellidos='Mata Solís',
                cedula='4-3333-4444',
                telefono_principal='8444-3333',
                telefono_secundario='2666-7777',
                email='luis.mata@email.com',
                provincia='Guanacaste',
                canton='Liberia',
                distrito='Liberia',
                direccion_exacta='Centro de Liberia, del Banco Popular, 150 metros norte, oficina médica',
                tipo_entrega='sucursal'
            )
        ]
        
        db.session.add_all(clientes_ejemplo_cr)
        db.session.commit()
        print("✅ Clientes de ejemplo de Costa Rica creados exitosamente")
        print("📋 Clientes creados:")
        for cliente in clientes_ejemplo_cr:
            print(f"   • {cliente.codigo_cliente}: {cliente.nombre} {cliente.apellidos} ({cliente.cedula})")
        
    except Exception as e:
        print(f"Error al crear clientes de ejemplo de Costa Rica: {e}")
        db.session.rollback()

# ==================== RUTAS DEL SISTEMA DE DESPACHOS ====================

@app.route('/despachos')
@role_required(['admin', 'operador'])
def despacho_paquetes():
    """Página principal de despachos"""
    # Verificar si hay un lote de despacho abierto
    lote_abierto = Lote.query.filter_by(
        tipo_lote='despacho', 
        estado='abierto'
    ).first()
    
    # Obtener paquetes disponibles para despacho (recibidos y no asignados a lote de despacho)
    paquetes_disponibles = Paquete.query.filter(
        Paquete.estado == 'recibido',
        ~Paquete.id.in_(
            db.session.query(Paquete.id).filter(
                Paquete.lote_id.in_(
                    db.session.query(Lote.id).filter(Lote.tipo_lote == 'despacho')
                )
            )
        )
    ).all()
    
    # Obtener mensajeros disponibles
    mensajeros = Usuario.query.filter_by(rol='mensajero', activo=True).all()
    
    return render_template('despacho_paquetes.html', 
                         lote_abierto=lote_abierto,
                         paquetes_disponibles=paquetes_disponibles,
                         mensajeros=mensajeros)

@app.route('/crear_lote_despacho', methods=['POST'])
@role_required(['admin', 'operador'])
def crear_lote_despacho():
    """Crear un nuevo lote de despacho"""
    try:
        numero_guia = request.form.get('numero_guia')
        destino_despacho = request.form.get('destino_despacho')  # 'domicilio' o 'sucursal'
        mensajero_id = request.form.get('mensajero_id') if destino_despacho == 'domicilio' else None
        
        if not numero_guia or not destino_despacho:
            flash('Número de guía y destino de despacho son obligatorios', 'error')
            return redirect(url_for('despacho_paquetes'))
        
        # Verificar que no hay otro lote de despacho abierto
        lote_existente = Lote.query.filter_by(tipo_lote='despacho', estado='abierto').first()
        if lote_existente:
            flash('Ya existe un lote de despacho abierto. Ciérrelo antes de crear uno nuevo.', 'error')
            return redirect(url_for('despacho_paquetes'))
        
        # Crear nuevo lote de despacho
        nuevo_lote = Lote(
            numero_guia=numero_guia,
            tipo_lote='despacho',
            destino_despacho=destino_despacho,
            mensajero_id=int(mensajero_id) if mensajero_id else None,
            usuario_apertura_id=session['user_id']
        )
        
        db.session.add(nuevo_lote)
        db.session.commit()
        
        flash(f'Lote de despacho {nuevo_lote.numero_lote} creado exitosamente', 'success')
        return redirect(url_for('despacho_paquetes'))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error al crear lote de despacho: {str(e)}', 'error')
        return redirect(url_for('despacho_paquetes'))

@app.route('/agregar_paquete_despacho', methods=['POST'])
@role_required(['admin', 'operador'])
def agregar_paquete_despacho():
    """Agregar paquete a lote de despacho"""
    try:
        numero_seguimiento = request.form.get('numero_seguimiento')
        
        if not numero_seguimiento:
            return jsonify({'success': False, 'message': 'Número de seguimiento requerido'})
        
        # Buscar el paquete
        paquete = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first()
        if not paquete:
            return jsonify({'success': False, 'message': 'Paquete no encontrado'})
        
        # Verificar que el paquete esté en estado 'en_bodega' (disponible para despacho)
        if paquete.estado != 'en_bodega':
            return jsonify({'success': False, 'message': 'El paquete debe estar en bodega (disponible para despacho)'})
        
        # Verificar que no esté ya en un lote de despacho
        if paquete.lote and paquete.lote.tipo_lote == 'despacho':
            return jsonify({'success': False, 'message': 'El paquete ya está en un lote de despacho'})
        
        # Buscar lote de despacho abierto
        lote_abierto = Lote.query.filter_by(tipo_lote='despacho', estado='abierto').first()
        if not lote_abierto:
            return jsonify({'success': False, 'message': 'No hay lote de despacho abierto'})
        
        # Asignar paquete al lote
        paquete.lote_id = lote_abierto.id
        paquete.estado = 'en_transito'
        
        # Actualizar totales del lote
        lote_abierto.actualizar_totales()
        
        db.session.commit()
        
        return jsonify({
            'success': True, 
            'message': f'Paquete {numero_seguimiento} agregado al lote',
            'paquete': {
                'numero_seguimiento': paquete.numero_seguimiento,
                'cliente': f"{paquete.cliente.nombre} {paquete.cliente.apellidos}",
                'peso': paquete.peso_libras,
                'precio': paquete.precio_total
            }
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})

@app.route('/mensajero_dashboard')
@role_required(['mensajero'])
def mensajero_dashboard():
    """Dashboard para mensajeros"""
    # Obtener lotes asignados al mensajero
    lotes_asignados = Lote.query.filter_by(
        mensajero_id=session['user_id'],
        tipo_lote='despacho'
    ).order_by(Lote.fecha_apertura.desc()).all()
    
    # Estadísticas del mensajero
    total_lotes = len(lotes_asignados)
    lotes_abiertos = len([l for l in lotes_asignados if l.estado == 'abierto'])
    lotes_cerrados = len([l for l in lotes_asignados if l.estado == 'cerrado'])
    
    return render_template('mensajero_dashboard.html',
                         lotes_asignados=lotes_asignados,
                         total_lotes=total_lotes,
                         lotes_abiertos=lotes_abiertos,
                         lotes_cerrados=lotes_cerrados)

@app.route('/ver_lote_mensajero/<int:lote_id>')
@role_required(['mensajero'])
def ver_lote_mensajero(lote_id):
    """Vista detallada del lote para mensajero con información de clientes"""
    lote = Lote.query.get_or_404(lote_id)
    
    # Verificar que el lote esté asignado al mensajero actual
    if lote.mensajero_id != session['user_id']:
        flash('No tienes permisos para ver este lote', 'error')
        return redirect(url_for('mensajero_dashboard'))
    
    # Obtener paquetes del lote con información detallada de clientes
    paquetes_con_clientes = []
    for paquete in lote.paquetes:
        cliente = paquete.cliente
        paquetes_con_clientes.append({
            'paquete': paquete,
            'cliente': cliente,
            'direccion_completa': f"{cliente.direccion_exacta}, {cliente.distrito}, {cliente.canton}, {cliente.provincia}",
            'telefonos': f"{cliente.telefono_principal}" + (f" / {cliente.telefono_secundario}" if cliente.telefono_secundario else "")
        })
    
    return render_template('lote_mensajero.html',
                         lote=lote,
                         paquetes_con_clientes=paquetes_con_clientes)

@app.route('/ruta_diaria_mensajero')
@role_required(['mensajero'])
def ruta_diaria_mensajero():
    """Vista de ruta diaria para mensajero - Funcionalidad futura"""
    # Obtener todos los lotes asignados al mensajero para el día actual
    fecha_hoy = datetime.utcnow().date()
    
    lotes_hoy = Lote.query.filter(
        Lote.mensajero_id == session['user_id'],
        Lote.tipo_lote == 'despacho',
        db.func.date(Lote.fecha_apertura) == fecha_hoy
    ).order_by(Lote.fecha_apertura.asc()).all()
    
    # Preparar datos para la ruta diaria
    ruta_diaria = []
    total_paquetes = 0
    total_entregados = 0
    
    for lote in lotes_hoy:
        paquetes_lote = []
        for paquete in lote.paquetes:
            if paquete.cliente.tipo_entrega == 'domicilio':  # Solo entregas a domicilio
                paquetes_lote.append({
                    'paquete': paquete,
                    'cliente': paquete.cliente,
                    'direccion_completa': f"{paquete.cliente.direccion_exacta}, {paquete.cliente.distrito}, {paquete.cliente.canton}, {paquete.cliente.provincia}",
                    'telefonos': f"{paquete.cliente.telefono_principal}" + (f" / {paquete.cliente.telefono_secundario}" if paquete.cliente.telefono_secundario else ""),
                    'entregado': paquete.estado == 'entregado'
                })
                total_paquetes += 1
                if paquete.estado == 'entregado':
                    total_entregados += 1
        
        if paquetes_lote:  # Solo agregar lotes con entregas a domicilio
            ruta_diaria.append({
                'lote': lote,
                'paquetes': paquetes_lote
            })
    
    # Estadísticas de la ruta
    porcentaje_entrega = (total_entregados / total_paquetes * 100) if total_paquetes > 0 else 0
    
    return render_template('ruta_diaria_mensajero.html',
                         ruta_diaria=ruta_diaria,
                         total_paquetes=total_paquetes,
                         total_entregados=total_entregados,
                         porcentaje_entrega=round(porcentaje_entrega, 1),
                         fecha_hoy=fecha_hoy)

@app.route('/lote/<int:lote_id>/cerrar', methods=['POST'])
@role_required(['admin', 'operador'])
def cerrar_lote_recepcion(lote_id):
    """Cerrar lote de recepción"""
    try:
        lote = Lote.query.get_or_404(lote_id)
        
        # Verificar que es un lote de recepción
        if lote.tipo_lote != 'recepcion':
            return jsonify({'success': False, 'message': 'Solo se pueden cerrar lotes de recepción con esta función'}), 400
        
        # Verificar que el lote está abierto
        if lote.estado != 'abierto':
            return jsonify({'success': False, 'message': 'El lote ya está cerrado'}), 400
        
        # Cerrar el lote
        lote.estado = 'cerrado'
        lote.fecha_cierre = datetime.utcnow()
        lote.usuario_cierre_id = session['user_id']
        
        db.session.commit()
        
        return jsonify({
            'success': True, 
            'message': f'Lote {lote.numero_lote} cerrado exitosamente',
            'redirect': url_for('listar_lotes')
        })
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'Error al cerrar el lote: {str(e)}'}), 500

@app.route('/cerrar_lote_despacho/<int:lote_id>', methods=['POST'])
@role_required(['admin', 'operador', 'mensajero'])
def cerrar_lote_despacho(lote_id):
    """Cerrar lote de despacho y cambiar estado de paquetes a 'en_camino'"""
    try:
        lote = Lote.query.get_or_404(lote_id)
        
        # Verificar permisos: admin/operador pueden cerrar cualquier lote, mensajero solo los suyos
        if session['rol'] == 'mensajero' and lote.mensajero_id != session['user_id']:
            flash('No tienes permisos para cerrar este lote', 'error')
            return redirect(url_for('mensajero_dashboard'))
        
        # Verificar que el lote esté abierto
        if lote.estado != 'abierto':
            flash('Este lote ya está cerrado', 'error')
            return redirect(request.referrer or url_for('despacho_paquetes'))
        
        # Verificar que el lote tenga paquetes
        if lote.total_paquetes == 0:
            flash('No se puede cerrar un lote sin paquetes', 'error')
            return redirect(request.referrer or url_for('despacho_paquetes'))
        
        # Cerrar el lote
        lote.estado = 'cerrado'
        lote.fecha_cierre = datetime.utcnow()
        lote.usuario_cierre_id = session['user_id']
        
        # Cambiar estado de todos los paquetes del lote a 'en_camino'
        paquetes_actualizados = 0
        for paquete in lote.paquetes:
            if paquete.estado == 'en_transito':
                paquete.estado = 'en_camino'
                paquetes_actualizados += 1
        
        db.session.commit()
        
        flash(f'Lote {lote.numero_lote} cerrado exitosamente. {paquetes_actualizados} paquetes cambiados a estado "en camino"', 'success')
        
        # Redirigir según el rol
        if session['rol'] == 'mensajero':
            return redirect(url_for('mensajero_dashboard'))
        else:
            return redirect(url_for('despacho_paquetes'))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error al cerrar lote: {str(e)}', 'error')
        return redirect(request.referrer or url_for('despacho_paquetes'))

@app.route('/marcar_paquete_entregado/<int:paquete_id>', methods=['POST'])
@role_required(['mensajero'])
def marcar_paquete_entregado(paquete_id):
    """Marcar paquete como entregado"""
    try:
        paquete = Paquete.query.get_or_404(paquete_id)
        
        # Verificar que el paquete pertenezca a un lote de despacho válido
        if not paquete.lote or paquete.lote.tipo_lote != 'despacho':
            return jsonify({
                'success': False, 
                'message': 'No se puede entregar el paquete: debe estar asignado a un lote de despacho válido.'
            })
            
        # Verificar que el paquete pertenezca a un lote del mensajero actual
        if paquete.lote.mensajero_id != session['user_id']:
            return jsonify({
                'success': False, 
                'message': 'No tienes permisos para marcar este paquete como entregado.'
            })
        
        # Verificar que el lote de despacho no esté cerrado
        if paquete.lote.estado == 'cerrado':
            return jsonify({
                'success': False, 
                'message': 'No se puede entregar el paquete: el lote de despacho está cerrado.'
            })
        
        # Verificar que el paquete esté en estado válido para entrega
        if paquete.estado not in ['en_transito', 'en_camino', 'en_espera_despacho']:
            return jsonify({
                'success': False, 
                'message': f'No se puede entregar el paquete: estado actual "{paquete.estado}" no es válido para entrega.'
            })
        
        # Registrar el estado anterior para el historial
        estado_anterior = paquete.estado
        
        # Marcar como entregado
        paquete.estado = 'entregado'
        paquete.fecha_entrega = datetime.utcnow()
        
        # Registrar el cambio de estado
        nuevo_estado = EstadoPaquete(
            paquete_id=paquete.id,
            estado='entregado',
            ubicacion='Entregado al cliente',
            descripcion=f'Entrega realizada por mensajero. Estado anterior: {estado_anterior}',
            usuario_id=session['user_id']
        )
        db.session.add(nuevo_estado)
        
        db.session.commit()
        
        app.logger.info(f'Paquete {paquete.numero_seguimiento} marcado como entregado por el usuario {session["user_id"]}')
        
        return jsonify({
            'success': True, 
            'message': f'Paquete {paquete.numero_seguimiento} marcado como entregado exitosamente.',
            'nuevo_estado': 'entregado'
        })
        
    except Exception as e:
        db.session.rollback()
        app.logger.error(f'Error al marcar paquete como entregado: {str(e)}')
        return jsonify({
            'success': False, 
            'message': f'Error al procesar la entrega: {str(e)}'
        })

@app.route('/trazabilidad_paquete/<numero_seguimiento>')
@role_required(['admin', 'operador', 'cliente', 'mensajero'])
def trazabilidad_paquete(numero_seguimiento):
    """Ver trazabilidad completa de un paquete"""
    paquete = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first_or_404()
    
    # Construir historial de trazabilidad
    trazabilidad = []
    
    # 1. Recepción
    trazabilidad.append({
        'fecha': paquete.fecha_registro,
        'estado': 'Recibido',
        'descripcion': f'Paquete recibido en lote {paquete.lote.numero_lote if paquete.lote and paquete.lote.tipo_lote == "recepcion" else "N/A"}',
        'ubicacion': 'Centro de Recepción',
        'icono': 'fas fa-inbox',
        'color': 'primary'
    })
    
    # 2. En bodega (si está en estado recibido)
    if paquete.estado in ['recibido', 'en_transito', 'en_camino', 'entregado']:
        trazabilidad.append({
            'fecha': paquete.fecha_registro,
            'estado': 'En Bodega',
            'descripcion': 'Paquete almacenado en bodega, disponible para despacho',
            'ubicacion': 'Bodega Principal',
            'icono': 'fas fa-warehouse',
            'color': 'info'
        })
    
    # 3. En lote de despacho
    if paquete.lote and paquete.lote.tipo_lote == 'despacho':
        trazabilidad.append({
            'fecha': paquete.lote.fecha_apertura,
            'estado': 'En Lote de Despacho',
            'descripcion': f'Asignado a lote de despacho {paquete.lote.numero_lote}',
            'ubicacion': f'Lote {paquete.lote.numero_lote}',
            'icono': 'fas fa-truck-loading',
            'color': 'warning'
        })
    
    # 4. En camino (si el lote está cerrado)
    if paquete.estado in ['en_camino', 'entregado'] and paquete.lote and paquete.lote.estado == 'cerrado':
        trazabilidad.append({
            'fecha': paquete.lote.fecha_cierre,
            'estado': 'En Camino',
            'descripcion': f'Paquete en ruta de entrega con mensajero {paquete.lote.mensajero.nombre if paquete.lote.mensajero else "N/A"}',
            'ubicacion': 'En Ruta',
            'icono': 'fas fa-truck',
            'color': 'success'
        })
    
    # 5. Entregado
    if paquete.estado == 'entregado':
        trazabilidad.append({
            'fecha': paquete.fecha_entrega if hasattr(paquete, 'fecha_entrega') and paquete.fecha_entrega else datetime.utcnow(),
            'estado': 'Entregado',
            'descripcion': 'Paquete entregado exitosamente al cliente',
            'ubicacion': 'Destino Final',
            'icono': 'fas fa-check-circle',
            'color': 'success'
        })
    
    return render_template('trazabilidad_paquete.html',
                         paquete=paquete,
                         trazabilidad=trazabilidad)

# ==========================================
# SISTEMA AVANZADO DE ENTREGA Y COBRO
# ==========================================

@app.route('/dashboard_entrega')
@role_required(['mensajero', 'agente_sucursal'])
def dashboard_entrega():
    """Dashboard especializado para roles de entrega"""
    usuario = Usuario.query.get(session['user_id'])
    
    # Filtrar paquetes según el rol
    if usuario.rol == 'mensajero':
        # Mensajeros ven paquetes de sus lotes asignados
        paquetes_pendientes = db.session.query(Paquete).join(Lote).filter(
            Lote.mensajero_id == session['user_id'],
            Lote.estado == 'cerrado',
            Paquete.estado.in_(['en_camino', 'en_ruta_sucursal'])
        ).all()
    else:  # agente_sucursal
        # Agentes de sucursal ven paquetes de su sucursal
        paquetes_pendientes = Paquete.query.filter(
            Paquete.sucursal_entrega_id == usuario.sucursal_id,
            Paquete.estado.in_(['en_sucursal', 'listo_entrega'])
        ).all()
    
    # Estadísticas
    total_pendientes = len(paquetes_pendientes)
    total_entregados_hoy = ReciboCobro.query.filter(
        ReciboCobro.usuario_entrega_id == session['user_id'],
        db.func.date(ReciboCobro.fecha_cobro) == datetime.utcnow().date()
    ).count()
    
    monto_cobrado_hoy = db.session.query(db.func.sum(ReciboCobro.monto_cobrado)).filter(
        ReciboCobro.usuario_entrega_id == session['user_id'],
        db.func.date(ReciboCobro.fecha_cobro) == datetime.utcnow().date(),
        ReciboCobro.activo == True
    ).scalar() or 0
    
    return render_template('dashboard_entrega.html',
                         paquetes_pendientes=paquetes_pendientes,
                         total_pendientes=total_pendientes,
                         total_entregados_hoy=total_entregados_hoy,
                         monto_cobrado_hoy=monto_cobrado_hoy,
                         usuario=usuario)

@app.route('/buscar_paquete_entrega', methods=['POST'])
@role_required(['mensajero', 'agente_sucursal'])
def buscar_paquete_entrega():
    """Buscar paquete para entrega por tracking o cliente"""
    try:
        termino_busqueda = request.form.get('termino_busqueda', '').strip()
        
        if not termino_busqueda:
            return jsonify({'success': False, 'message': 'Ingrese un término de búsqueda'})
        
        # Buscar por número de seguimiento o nombre de cliente
        paquete = db.session.query(Paquete).join(Cliente).filter(
            db.or_(
                Paquete.numero_seguimiento.ilike(f'%{termino_busqueda}%'),
                Cliente.nombre.ilike(f'%{termino_busqueda}%'),
                Cliente.apellidos.ilike(f'%{termino_busqueda}%')
            )
        ).first()
        
        if not paquete:
            return jsonify({'success': False, 'message': 'Paquete no encontrado'})
        
        # Verificar permisos según rol
        usuario = Usuario.query.get(session['user_id'])
        if usuario.rol == 'mensajero':
            if not paquete.lote or paquete.lote.mensajero_id != session['user_id']:
                return jsonify({'success': False, 'message': 'No tienes permisos para este paquete'})
        elif usuario.rol == 'agente_sucursal':
            if paquete.sucursal_entrega_id != usuario.sucursal_id:
                return jsonify({'success': False, 'message': 'Este paquete no pertenece a tu sucursal'})
        
        # Verificar que el paquete esté listo para entrega
        if paquete.estado not in ['en_camino', 'en_ruta_sucursal', 'en_sucursal', 'listo_entrega']:
            return jsonify({'success': False, 'message': 'El paquete no está listo para entrega'})
        
        return jsonify({
            'success': True,
            'paquete': {
                'id': paquete.id,
                'numero_seguimiento': paquete.numero_seguimiento,
                'warehouse_code': paquete.warehouse_code,
                'descripcion': paquete.descripcion,
                'peso_libras': paquete.peso_libras,
                'precio_total': paquete.precio_total,
                'cliente_nombre': f"{paquete.cliente.nombre} {paquete.cliente.apellidos}",
                'cliente_telefono': paquete.cliente.telefono_principal,
                'cliente_direccion': paquete.cliente.direccion_exacta,
                'estado': paquete.estado
            }
        })
        
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error en la búsqueda: {str(e)}'})

@app.route('/procesar_entrega/<int:paquete_id>', methods=['POST'])
@role_required(['mensajero', 'agente_sucursal'])
def procesar_entrega(paquete_id):
    """Procesar entrega de paquete con cobro y generación de recibo inmutable"""
    try:
        paquete = Paquete.query.get_or_404(paquete_id)
        
        # Verificar que el paquete pertenezca a un lote de despacho válido
        if not paquete.lote or paquete.lote.tipo_lote != 'despacho':
            flash('No se puede procesar la entrega: el paquete debe estar asignado a un lote de despacho válido.', 'error')
            return redirect(url_for('dashboard_entrega'))
        
        # Verificar que el lote de despacho no esté cerrado
        if paquete.lote.estado == 'cerrado':
            flash('No se puede procesar la entrega: el lote de despacho está cerrado.', 'error')
            return redirect(url_for('dashboard_entrega'))
        
        # Obtener datos del formulario
        metodo_pago = request.form.get('metodo_pago')
        numero_comprobante = request.form.get('numero_comprobante', '').strip()
        notas_entrega = request.form.get('notas_entrega', '').strip()
        
        # Validaciones
        if metodo_pago not in ['efectivo', 'sinpe', 'transferencia', 'datafono']:
            flash('Método de pago inválido', 'error')
            return redirect(url_for('dashboard_entrega'))
        
        # Para métodos digitales, el comprobante es obligatorio
        if metodo_pago in ['sinpe', 'transferencia', 'datafono'] and not numero_comprobante:
            flash('El número de comprobante es obligatorio para este método de pago', 'error')
            return redirect(url_for('dashboard_entrega'))
        
        # Verificar permisos según rol
        usuario = Usuario.query.get(session['user_id'])
        
        if usuario.rol == 'mensajero':
            # Verificar que el paquete pertenezca al mensajero actual
            if paquete.lote.mensajero_id != session['user_id']:
                flash('No tienes permisos para entregar este paquete', 'error')
                return redirect(url_for('dashboard_entrega'))
                
            # Verificar que el paquete esté en un estado válido para entrega
            if paquete.estado not in ['en_transito', 'en_camino', 'pendiente_entrega']:
                flash(f'El paquete no puede ser entregado en su estado actual: {paquete.estado}', 'error')
                return redirect(url_for('dashboard_entrega'))
                
        elif usuario.rol == 'agente_sucursal':
            # Verificar que el paquete esté asignado a la sucursal del agente
            if not paquete.sucursal_entrega_id or paquete.sucursal_entrega_id != usuario.sucursal_id:
                flash('Este paquete no está asignado a tu sucursal', 'error')
                return redirect(url_for('dashboard_entrega'))
                
            # Verificar que el paquete esté en un estado válido para entrega en sucursal
            if paquete.estado not in ['en_sucursal', 'listo_entrega']:
                flash(f'El paquete no está listo para entrega en sucursal. Estado actual: {paquete.estado}', 'error')
                return redirect(url_for('dashboard_entrega'))
        
        # Registrar el estado actual para el historial
        estado_anterior = paquete.estado
        
        # Crear recibo inmutable
        recibo = ReciboCobro()
        recibo.numero_recibo = recibo.generar_numero_recibo()
        recibo.paquete_id = paquete.id
        recibo.metodo_pago = metodo_pago
        recibo.numero_comprobante = numero_comprobante if numero_comprobante else None
        recibo.monto_cobrado = paquete.precio_total
        recibo.usuario_entrega_id = session['user_id']
        recibo.ubicacion_entrega = f"{usuario.sucursal_asignada.nombre}" if usuario.sucursal_id else "Domicilio"
        recibo.notas_entrega = notas_entrega
        
        # Calcular hash de seguridad para inmutabilidad
        recibo.hash_seguridad = recibo.calcular_hash_seguridad()
        
        # Actualizar estado del paquete
        paquete.estado = 'entregado'
        paquete.fecha_entregado = datetime.utcnow()
        paquete.recibo_numero = recibo.numero_recibo
        
        # Registrar estado en trazabilidad
        estado_entrega = EstadoPaquete(
            paquete_id=paquete.id,
            estado='entregado',
            ubicacion=recibo.ubicacion_entrega,
            descripcion=f'Paquete entregado - Pago: {metodo_pago.title()}',
            usuario_id=session['user_id']
        )
        
        # Guardar todo en la base de datos
        db.session.add(recibo)
        db.session.add(estado_entrega)
        db.session.commit()
        
        flash(f'Paquete {paquete.numero_seguimiento} entregado exitosamente. Recibo: {recibo.numero_recibo}', 'success')
        return redirect(url_for('ver_recibo', recibo_id=recibo.id))
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error al procesar entrega: {str(e)}', 'error')
        return redirect(url_for('dashboard_entrega'))

@app.route('/ver_recibo/<int:recibo_id>')
@role_required(['admin', 'operador', 'mensajero', 'agente_sucursal'])
def ver_recibo(recibo_id):
    """Ver recibo de cobro generado"""
    recibo = ReciboCobro.query.get_or_404(recibo_id)
    
    # Verificar permisos
    if session.get('rol') not in ['admin', 'operador']:
        if recibo.usuario_entrega_id != session['user_id']:
            flash('No tienes permisos para ver este recibo', 'error')
            return redirect(url_for('dashboard'))
    
    # Verificar integridad del recibo
    integridad_ok = recibo.verificar_integridad()
    
    return render_template('ver_recibo.html', 
                         recibo=recibo, 
                         integridad_ok=integridad_ok)

@app.route('/generar_recibo_pdf/<int:recibo_id>')
@role_required(['admin', 'operador', 'mensajero', 'agente_sucursal'])
def generar_recibo_pdf(recibo_id):
    """Generar PDF del recibo de cobro"""
    recibo = ReciboCobro.query.get_or_404(recibo_id)
    
    # Verificar permisos
    if session.get('rol') not in ['admin', 'operador']:
        if recibo.usuario_entrega_id != session['user_id']:
            flash('No tienes permisos para este recibo', 'error')
            return redirect(url_for('dashboard'))
    
    return render_template('recibo_pdf.html', recibo=recibo)

@app.route('/admin_recibos')
@role_required(['admin', 'operador'])
def admin_recibos():
    """Panel administrativo de recibos de cobro"""
    # Filtros
    fecha_desde = request.args.get('fecha_desde')
    fecha_hasta = request.args.get('fecha_hasta')
    metodo_pago = request.args.get('metodo_pago')
    usuario_entrega = request.args.get('usuario_entrega')
    
    query = ReciboCobro.query
    
    if fecha_desde:
        query = query.filter(ReciboCobro.fecha_cobro >= datetime.strptime(fecha_desde, '%Y-%m-%d'))
    if fecha_hasta:
        query = query.filter(ReciboCobro.fecha_cobro <= datetime.strptime(fecha_hasta, '%Y-%m-%d'))
    if metodo_pago:
        query = query.filter(ReciboCobro.metodo_pago == metodo_pago)
    if usuario_entrega:
        query = query.filter(ReciboCobro.usuario_entrega_id == usuario_entrega)
    
    recibos = query.order_by(ReciboCobro.fecha_cobro.desc()).all()
    
    # Estadísticas
    total_recibos = len(recibos)
    monto_total = sum(r.monto_cobrado for r in recibos if r.activo)
    
    # Usuarios de entrega para filtro
    usuarios_entrega = Usuario.query.filter(
        Usuario.rol.in_(['mensajero', 'agente_sucursal']),
        Usuario.activo == True
    ).all()
    
    return render_template('admin_recibos.html',
                         recibos=recibos,
                         total_recibos=total_recibos,
                         monto_total=monto_total,
                         usuarios_entrega=usuarios_entrega)

def actualizar_estado_paquetes():
    """Actualiza automáticamente los estados de los paquetes según su situación actual"""
    try:
        # Obtener la fecha actual
        ahora = datetime.utcnow()
        
        # 1. Paquetes en tránsito por más de 3 días marcar como en aduana
        limite_aduana = ahora - timedelta(days=3)
        paquetes_aduana = Paquete.query.filter(
            Paquete.estado == 'en_transito',
            Paquete.fecha_registro < limite_aduana
        ).all()
        
        for paquete in paquetes_aduana:
            paquete.estado = 'en_aduana'
            db.session.add(EstadoPaquete(
                paquete_id=paquete.id,
                estado='en_aduana',
                ubicacion='Aduana de Costa Rica',
                descripcion='Paquete retenido en aduana',
                usuario_id=1  # Sistema
            ))
        
        # 2. Paquetes en aduana por más de 2 días marcar como en bodega CR
        limite_bodega = ahora - timedelta(days=2)
        paquetes_bodega = Paquete.query.filter(
            Paquete.estado == 'en_aduana',
            Paquete.fecha_registro < limite_bodega
        ).all()
        
        for paquete in paquetes_bodega:
            paquete.estado = 'bodega_cr'
            db.session.add(EstadoPaquete(
                paquete_id=paquete.id,
                estado='bodega_cr',
                ubicacion='Bodega CR',
                descripcion='Paquete liberado de aduana y en bodega',
                usuario_id=1  # Sistema
            ))
        
        # 3. Verificar que todos los paquetes no entregados tengan un estado válido
        estados_no_entregados = ['recibido_miami', 'en_transito', 'en_aduana', 'bodega_cr', 
                               'en_centro_distribucion', 'en_ruta_sucursal', 'en_sucursal', 
                               'listo_entrega', 'en_camino', 'pendiente_entrega']
        
        # 3.1 Asegurar que no haya paquetes en estados no definidos
        paquetes_estado_invalido = Paquete.query.filter(
            ~Paquete.estado.in_(estados_no_entregados + ['entregado', 'devuelto', 'perdido'])
        ).all()
        
        for paquete in paquetes_estado_invalido:
            paquete.estado = 'bodega_cr'
            db.session.add(EstadoPaquete(
                paquete_id=paquete.id,
                estado='bodega_cr',
                ubicacion='Bodega CR',
                descripcion=f'Estado corregido automáticamente desde: {paquete.estado}',
                usuario_id=1  # Sistema
            ))
        
        # 3.2 Asegurar que los paquetes en_camino tengan un lote de despacho válido
        from sqlalchemy import or_
        
        # Obtener IDs de lotes de despacho abiertos
        lotes_despacho_abiertos = [l.id for l in Lote.query.filter_by(
            tipo_lote='despacho', 
            estado='abierto'
        ).all()]
        
        # Buscar paquetes en_camino que NO estén en un lote de despacho abierto
        paquetes_en_camino = Paquete.query.filter(
            Paquete.estado == 'en_camino',
            or_(
                Paquete.lote_id.is_(None),
                ~Paquete.lote_id.in_(lotes_despacho_abiertos)
            )
        ).all()
        
        for paquete in paquetes_en_camino:
            paquete.estado = 'bodega_cr'
            db.session.add(EstadoPaquete(
                paquete_id=paquete.id,
                estado='bodega_cr',
                ubicacion='Bodega CR',
                descripcion='Estado corregido: paquete sin lote de despacho válido',
                usuario_id=1  # Sistema
            ))
            
            # Si hay un lote pero está cerrado o no es de despacho, quitarlo
            if paquete.lote:
                paquete.lote_id = None
        
        # 3.3 Asegurar que los paquetes en bodega_cr no estén en ningún lote
        paquetes_bodega_con_lote = Paquete.query.filter(
            Paquete.estado == 'bodega_cr',
            Paquete.lote_id.isnot(None)
        ).all()
        
        for paquete in paquetes_bodega_con_lote:
            paquete.lote_id = None
        
        db.session.commit()
        return True
        
    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error al actualizar estados de paquetes: {str(e)}")
        return False
        app.logger.error(f'Error al actualizar estados de paquetes: {str(e)}')
        return 0

@app.before_request
def before_request():
    """Ejecutar antes de cada solicitud para mantener los estados actualizados"""
    # Solo ejecutar la actualización una vez cada 5 minutos para evitar sobrecarga
    if 'ultima_actualizacion_estados' not in g:
        g.ultima_actualizacion_estados = 0
    
    ahora = time.time()
    if ahora - g.ultima_actualizacion_estados > 300:  # 5 minutos
        actualizar_estado_paquetes()
        g.ultima_actualizacion_estados = ahora

@app.route('/trazabilidad_avanzada/<numero_seguimiento>')
@role_required(['admin', 'operador', 'cliente', 'mensajero', 'agente_sucursal'])
def trazabilidad_avanzada(numero_seguimiento):
    """Trazabilidad visual avanzada con barra de progreso"""
    paquete = Paquete.query.filter_by(numero_seguimiento=numero_seguimiento).first_or_404()
    
    # Verificar si el paquete está en CR y marcar automáticamente estados anteriores
    if paquete.estado == 'bodega_cr' and not paquete.fecha_recibido_miami:
        # Si el paquete está en bodega CR pero no tiene fecha de recepción en Miami,
        # asumimos que vino directamente a CR y marcamos automáticamente los estados anteriores
        paquete.fecha_recibido_miami = paquete.fecha_registro
        paquete.fecha_transito_cr = paquete.fecha_registro
        db.session.commit()
    
    # Determinar el tipo de entrega
    es_entrega_domicilio = paquete.tipo_entrega.lower() == 'domicilio'
    es_entregado = paquete.estado == 'entregado'
    
    # Si está entregado, todas las fechas deben estar completas
    if es_entregado:
        # Asegurarse de que todas las fechas tengan un valor
        if not paquete.fecha_recibido_miami:
            paquete.fecha_recibido_miami = paquete.fecha_registro
        if not paquete.fecha_transito_cr:
            paquete.fecha_transito_cr = paquete.fecha_recibido_miami or paquete.fecha_registro
        if not paquete.fecha_centro_distribucion:
            paquete.fecha_centro_distribucion = paquete.fecha_transito_cr or paquete.fecha_registro
        if not paquete.fecha_en_sucursal and not es_entrega_domicilio:
            paquete.fecha_en_sucursal = paquete.fecha_centro_distribucion or paquete.fecha_registro
        if not paquete.fecha_ruta_sucursal and es_entrega_domicilio:
            paquete.fecha_ruta_sucursal = paquete.fecha_centro_distribucion or paquete.fecha_registro
        
        db.session.commit()
    
    # Definir los estados base que aplican a todos los paquetes
    estados_base = [
        {
            'codigo': 'recibido_bodega',
            'nombre': 'Recibido en bodega',
            'fecha': paquete.fecha_recibido_miami or paquete.fecha_registro,
            'completado': es_entregado or bool(paquete.fecha_recibido_miami or paquete.fecha_registro),
            'icono': 'fas fa-warehouse',
            'color': 'success',
            'mostrar': True
        },
        {
            'codigo': 'transito_cr',
            'nombre': 'En tránsito a CR',
            'fecha': paquete.fecha_transito_cr,
            'completado': es_entregado or bool(paquete.fecha_transito_cr),
            'icono': 'fas fa-plane',
            'color': 'success' if es_entregado else 'warning',
            'mostrar': True
        },
        {
            'codigo': 'bodega_cr',
            'nombre': 'Bodega CR',
            'fecha': paquete.fecha_centro_distribucion,
            'completado': es_entregado or bool(paquete.fecha_centro_distribucion),
            'icono': 'fas fa-warehouse',
            'color': 'success',
            'mostrar': True
        }
    ]
    
    # Inicializar lista de estados de progreso con los estados base
    estados_progreso = estados_base.copy()
    
    # La variable es_entrega_domicilio ya está definida al inicio
    
    # Agregar estados específicos según el tipo de entrega
    if es_entrega_domicilio:
        # Para entregas a domicilio, mostrar "En ruta a domicilio"
        estados_progreso.append({
            'codigo': 'ruta_domicilio',
            'nombre': 'En ruta a domicilio',
            'fecha': paquete.fecha_ruta_sucursal,
            'completado': es_entregado or bool(paquete.fecha_ruta_sucursal),
            'icono': 'fas fa-truck',
            'color': 'success' if es_entregado else 'info',
            'mostrar': True
        })
    else:
        # Para retiro en sucursal, solo mostrar cuando esté listo para retirar
        if paquete.estado in ['listo_entrega', 'entregado']:
            estados_progreso.append({
                'codigo': 'listo_entrega',
                'nombre': 'Sucursal (Listo para retirar)',
                'fecha': paquete.fecha_en_sucursal,
                'completado': es_entregado or bool(paquete.fecha_en_sucursal),
                'icono': 'fas fa-store',
                'color': 'success',
                'mostrar': True
            })
    
    # Si el paquete ya fue entregado, agregamos el estado final
    if paquete.estado == 'entregado':
        estados_progreso.append({
            'codigo': 'entregado',
            'nombre': 'Entregado',
            'fecha': paquete.fecha_entregado,
            'completado': True,
            'icono': 'fas fa-check-circle',
            'color': 'success',
            'mostrar': True
        })
    
    # Filtrar solo los estados que deben mostrarse
    estados_visibles = [e for e in estados_progreso if e.get('mostrar', True)]
    
    # Calcular progreso basado en estados completados visibles
    estados_completados = sum(1 for estado in estados_visibles if estado['completado'])
    total_estados = len(estados_visibles)
    porcentaje_progreso = (estados_completados / total_estados) * 100 if total_estados > 0 else 0
    
    # Mapear el estado actual a un formato legible
    mapeo_estados = {
        'recibido': 'RECIBIDO EN BODEGA',
        'recibido_miami': 'RECIBIDO EN BODEGA',
        'transito_cr': 'EN TRÁNSITO A CR',
        'bodega_cr': 'BODEGA CR',
        'en_espera_despacho': 'EN ESPERA DE DESPACHO A DOMICILIO',
        'ruta_domicilio': 'EN RUTA A DOMICILIO',
        'entregado': 'ENTREGADO',
        'listo_entrega': 'LISTO PARA RETIRAR' if not es_entrega_domicilio else 'LISTO PARA ENTREGA'
    }
    estado_actual = mapeo_estados.get(paquete.estado, paquete.estado.upper().replace('_', ' '))
    
    return render_template('trazabilidad_avanzada.html',
                         paquete=paquete,
                         estados_progreso=estados_progreso,
                         porcentaje_progreso=porcentaje_progreso,
                         estado_actual=estado_actual)

if __name__ == '__main__':
    with app.app_context():
        inicializar_base_datos()
    app.run(debug=True)
