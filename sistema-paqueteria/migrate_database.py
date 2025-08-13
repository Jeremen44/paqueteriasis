#!/usr/bin/env python3
"""
Script de migración de base de datos para agregar nuevas columnas al modelo Usuario
y crear las nuevas tablas para el sistema avanzado de entrega y cobro.
"""

import sqlite3
import os
from datetime import datetime

def migrate_database():
    """Migra la base de datos existente agregando las nuevas columnas y tablas"""
    
    db_path = 'instance/paqueteria.db'
    
    if not os.path.exists(db_path):
        print(f"ERROR: No se encontró la base de datos en {db_path}")
        print("Ejecuta la aplicación primero para crear la base de datos inicial.")
        return False
    
    print(f"INICIANDO: Migración de base de datos: {db_path}")
    
    # Crear backup de la base de datos
    backup_path = f'paqueteria_backup_{datetime.now().strftime("%Y%m%d_%H%M%S")}.db'
    
    try:
        import shutil
        shutil.copy2(db_path, backup_path)
        print(f"OK: Backup creado: {backup_path}")
    except Exception as e:
        print(f"ADVERTENCIA: No se pudo crear backup: {e}")
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    try:
        print("VERIFICANDO: Estructura actual de la tabla usuario...")
        
        # Obtener información de la tabla usuario actual
        cursor.execute("PRAGMA table_info(usuario)")
        columns = cursor.fetchall()
        existing_columns = [col[1] for col in columns]
        
        print(f"Columnas existentes: {existing_columns}")
        
        # Lista de nuevas columnas a agregar
        new_columns = [
            ('sucursal_id', 'INTEGER'),
            ('telefono', 'VARCHAR(20)'),
            ('cedula', 'VARCHAR(20)'),
            ('direccion', 'TEXT'),
            ('codigo_empleado', 'VARCHAR(20)'),
            ('fecha_contratacion', 'DATETIME'),
            ('supervisor_id', 'INTEGER')
        ]
        
        # Agregar columnas faltantes
        for column_name, column_type in new_columns:
            if column_name not in existing_columns:
                try:
                    sql = f"ALTER TABLE usuario ADD COLUMN {column_name} {column_type}"
                    cursor.execute(sql)
                    print(f"OK: Agregada columna: {column_name}")
                except sqlite3.Error as e:
                    print(f"ERROR: Error agregando columna {column_name}: {e}")
        
        # Crear tabla SucursalEntrega si no existe
        print("CREANDO: Tabla sucursal_entrega...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sucursal_entrega (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre VARCHAR(100) NOT NULL,
                codigo VARCHAR(20) UNIQUE NOT NULL,
                direccion TEXT NOT NULL,
                telefono VARCHAR(20),
                email VARCHAR(120),
                provincia VARCHAR(50) NOT NULL,
                canton VARCHAR(50) NOT NULL,
                distrito VARCHAR(50) NOT NULL,
                activa BOOLEAN DEFAULT 1,
                fecha_creacion DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        ''')
        print("OK: Tabla sucursal_entrega creada/verificada")
        
        # Crear tabla EstadoPaquete si no existe
        print("CREANDO: Tabla estado_paquete...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS estado_paquete (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                paquete_id INTEGER NOT NULL,
                estado_anterior VARCHAR(50),
                estado_nuevo VARCHAR(50) NOT NULL,
                fecha_cambio DATETIME DEFAULT CURRENT_TIMESTAMP,
                usuario_id INTEGER,
                ubicacion VARCHAR(100),
                descripcion TEXT,
                FOREIGN KEY (paquete_id) REFERENCES paquete (id),
                FOREIGN KEY (usuario_id) REFERENCES usuario (id)
            )
        ''')
        print("OK: Tabla estado_paquete creada/verificada")
        
        # Crear tabla ReciboCobro si no existe
        print("CREANDO: Tabla recibo_cobro...")
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS recibo_cobro (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                numero_recibo VARCHAR(50) UNIQUE NOT NULL,
                paquete_id INTEGER NOT NULL,
                usuario_entrega_id INTEGER NOT NULL,
                fecha_cobro DATETIME DEFAULT CURRENT_TIMESTAMP,
                fecha_creacion DATETIME DEFAULT CURRENT_TIMESTAMP,
                monto_cobrado DECIMAL(10,2) NOT NULL,
                metodo_pago VARCHAR(20) NOT NULL,
                numero_comprobante VARCHAR(100),
                ubicacion_entrega VARCHAR(200),
                notas_entrega TEXT,
                hash_seguridad VARCHAR(64) NOT NULL,
                activo BOOLEAN DEFAULT 1,
                FOREIGN KEY (paquete_id) REFERENCES paquete (id),
                FOREIGN KEY (usuario_entrega_id) REFERENCES usuario (id)
            )
        ''')
        print("OK: Tabla recibo_cobro creada/verificada")
        
        # Verificar si necesitamos agregar columnas al modelo Paquete
        print("VERIFICANDO: Estructura de la tabla paquete...")
        cursor.execute("PRAGMA table_info(paquete)")
        paquete_columns = cursor.fetchall()
        existing_paquete_columns = [col[1] for col in paquete_columns]
        
        # Nuevas columnas para el modelo Paquete
        paquete_new_columns = [
            ('precio_por_libra', 'DECIMAL(10,2)'),
            ('sucursal_entrega_id', 'INTEGER'),
            ('numero_guia', 'VARCHAR(50)'),
            ('recibo_numero', 'VARCHAR(50)'),
            ('fecha_recibido_miami', 'DATETIME'),
            ('fecha_procesado_miami', 'DATETIME'),
            ('fecha_transito_cr', 'DATETIME'),
            ('fecha_centro_distribucion', 'DATETIME'),
            ('fecha_ruta_sucursal', 'DATETIME'),
            ('fecha_en_sucursal', 'DATETIME'),
            ('fecha_entregado', 'DATETIME')
        ]
        
        for column_name, column_type in paquete_new_columns:
            if column_name not in existing_paquete_columns:
                try:
                    sql = f"ALTER TABLE paquete ADD COLUMN {column_name} {column_type}"
                    cursor.execute(sql)
                    print(f"OK: Agregada columna a paquete: {column_name}")
                except sqlite3.Error as e:
                    print(f"ERROR: Error agregando columna {column_name} a paquete: {e}")
        
        # Insertar sucursales de ejemplo si la tabla está vacía
        cursor.execute("SELECT COUNT(*) FROM sucursal_entrega")
        if cursor.fetchone()[0] == 0:
            print("INSERTANDO: Sucursales de ejemplo...")
            sucursales_ejemplo = [
                ('Sucursal Central San José', 'SJ001', 'Avenida Central, San José Centro', '2222-3333', 'central@paqueteria.com', 'San José', 'San José', 'Carmen'),
                ('Sucursal Cartago', 'CA001', 'Calle Principal, Cartago Centro', '2551-4444', 'cartago@paqueteria.com', 'Cartago', 'Cartago', 'Oriental'),
                ('Sucursal Alajuela', 'AL001', 'Avenida 2, Alajuela Centro', '2441-5555', 'alajuela@paqueteria.com', 'Alajuela', 'Alajuela', 'Alajuela')
            ]
            
            for sucursal in sucursales_ejemplo:
                cursor.execute('''
                    INSERT INTO sucursal_entrega (nombre, codigo, direccion, telefono, email, provincia, canton, distrito)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ''', sucursal)
            print("OK: Sucursales de ejemplo insertadas")
        
        # Actualizar precios por libra en paquetes existentes si están en NULL
        print("ACTUALIZANDO: Precios por libra en paquetes existentes...")
        cursor.execute('''
            UPDATE paquete 
            SET precio_por_libra = CASE 
                WHEN tipo_libra = 'salud' THEN 7.50
                ELSE 7.00
            END
            WHERE precio_por_libra IS NULL
        ''')
        
        # Commit de todos los cambios
        conn.commit()
        print("OK: Migración completada exitosamente!")
        
        # Mostrar resumen
        print("\nRESUMEN DE MIGRACION:")
        cursor.execute("SELECT COUNT(*) FROM usuario")
        print(f"   - Usuarios: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM cliente")
        print(f"   - Clientes: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM paquete")
        print(f"   - Paquetes: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM sucursal_entrega")
        print(f"   - Sucursales: {cursor.fetchone()[0]}")
        
        cursor.execute("SELECT COUNT(*) FROM recibo_cobro")
        print(f"   - Recibos: {cursor.fetchone()[0]}")
        
        print(f"\nOK: Base de datos migrada correctamente!")
        print(f"BACKUP: Guardado en: {backup_path}")
        
        return True
        
    except sqlite3.Error as e:
        print(f"ERROR: Error durante la migración: {e}")
        conn.rollback()
        return False
        
    finally:
        conn.close()

if __name__ == "__main__":
    print("SCRIPT DE MIGRACION - SISTEMA DE PAQUETERIA")
    print("=" * 50)
    
    success = migrate_database()
    
    if success:
        print("\nEXITO: Migración completada exitosamente!")
        print("Ya puedes ejecutar la aplicación con las nuevas funcionalidades.")
    else:
        print("\nERROR: La migración falló. Revisa los errores arriba.")
        print("Si es necesario, restaura el backup y contacta al administrador.")
