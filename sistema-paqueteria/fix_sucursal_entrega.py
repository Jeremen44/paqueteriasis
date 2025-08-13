#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script para corregir la tabla sucursal_entrega - agregar columnas faltantes
"""

import sqlite3
import os
import shutil
from datetime import datetime

def fix_sucursal_entrega_table():
    """Corregir la tabla sucursal_entrega agregando columnas faltantes"""
    
    # Ruta de la base de datos
    db_path = os.path.join('instance', 'paqueteria.db')
    
    if not os.path.exists(db_path):
        print(f"ERROR: No se encontro la base de datos en {db_path}")
        return False
    
    # Crear backup
    backup_path = f"{db_path}.backup_sucursal_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    try:
        shutil.copy2(db_path, backup_path)
        print(f"BACKUP creado: {backup_path}")
    except Exception as e:
        print(f"ERROR creando backup: {e}")
        return False
    
    try:
        # Conectar a la base de datos
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        
        # Verificar si la tabla existe
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='sucursal_entrega'")
        if not cursor.fetchone():
            print("La tabla sucursal_entrega no existe. Creando tabla completa...")
            
            # Crear la tabla completa
            cursor.execute("""
                CREATE TABLE sucursal_entrega (
                    id INTEGER PRIMARY KEY,
                    codigo_sucursal VARCHAR(20) UNIQUE NOT NULL,
                    nombre VARCHAR(100) NOT NULL,
                    direccion TEXT NOT NULL,
                    provincia VARCHAR(50) NOT NULL,
                    canton VARCHAR(50) NOT NULL,
                    distrito VARCHAR(50) NOT NULL,
                    telefono VARCHAR(20),
                    email VARCHAR(100),
                    horario_atencion TEXT,
                    activa BOOLEAN DEFAULT 1 NOT NULL,
                    fecha_creacion DATETIME DEFAULT CURRENT_TIMESTAMP
                )
            """)
            
            # Insertar datos de ejemplo
            cursor.execute("""
                INSERT INTO sucursal_entrega (codigo_sucursal, nombre, direccion, provincia, canton, distrito, telefono, email, horario_atencion)
                VALUES 
                ('SUC001', 'Sucursal San José Centro', 'Avenida Central, Calle 2-4', 'San José', 'San José', 'Carmen', '2222-3333', 'sanjose@paqueteria.com', 'Lunes a Viernes: 8:00-17:00, Sábados: 8:00-12:00'),
                ('SUC002', 'Sucursal Cartago', 'Calle 1, Avenida 3-5', 'Cartago', 'Cartago', 'Oriental', '2551-4444', 'cartago@paqueteria.com', 'Lunes a Viernes: 8:00-17:00'),
                ('SUC003', 'Sucursal Alajuela', 'Avenida 2, Calle Central', 'Alajuela', 'Alajuela', 'Alajuela', '2440-5555', 'alajuela@paqueteria.com', 'Lunes a Viernes: 8:00-17:00, Sábados: 8:00-12:00')
            """)
            
            print("EXITO: Tabla sucursal_entrega creada con datos de ejemplo")
            
        else:
            # La tabla existe, verificar columnas faltantes
            cursor.execute("PRAGMA table_info(sucursal_entrega)")
            columns = [column[1] for column in cursor.fetchall()]
            
            missing_columns = []
            required_columns = {
                'codigo_sucursal': 'VARCHAR(20) UNIQUE NOT NULL',
                'nombre': 'VARCHAR(100) NOT NULL',
                'direccion': 'TEXT NOT NULL',
                'provincia': 'VARCHAR(50) NOT NULL',
                'canton': 'VARCHAR(50) NOT NULL',
                'distrito': 'VARCHAR(50) NOT NULL',
                'telefono': 'VARCHAR(20)',
                'email': 'VARCHAR(100)',
                'horario_atencion': 'TEXT',
                'activa': 'BOOLEAN DEFAULT 1 NOT NULL',
                'fecha_creacion': 'DATETIME DEFAULT CURRENT_TIMESTAMP'
            }
            
            for col_name, col_def in required_columns.items():
                if col_name not in columns:
                    missing_columns.append((col_name, col_def))
            
            if missing_columns:
                print(f"Agregando {len(missing_columns)} columnas faltantes...")
                
                for col_name, col_def in missing_columns:
                    try:
                        # Para columnas NOT NULL, necesitamos un valor por defecto
                        if 'NOT NULL' in col_def and 'DEFAULT' not in col_def:
                            if col_name == 'codigo_sucursal':
                                cursor.execute(f"ALTER TABLE sucursal_entrega ADD COLUMN {col_name} VARCHAR(20) DEFAULT 'SUC000'")
                                # Actualizar valores únicos
                                cursor.execute("UPDATE sucursal_entrega SET codigo_sucursal = 'SUC' || printf('%03d', id) WHERE codigo_sucursal = 'SUC000'")
                            elif col_name in ['nombre', 'direccion', 'provincia', 'canton', 'distrito']:
                                cursor.execute(f"ALTER TABLE sucursal_entrega ADD COLUMN {col_name} TEXT DEFAULT 'Por definir'")
                        else:
                            cursor.execute(f"ALTER TABLE sucursal_entrega ADD COLUMN {col_name} {col_def}")
                        
                        print(f"  - Agregada columna: {col_name}")
                    except sqlite3.Error as e:
                        print(f"  - Error agregando {col_name}: {e}")
            else:
                print("OK: Todas las columnas ya existen en sucursal_entrega")
        
        # Confirmar cambios
        conn.commit()
        
        # Verificar estructura final
        cursor.execute("PRAGMA table_info(sucursal_entrega)")
        final_columns = cursor.fetchall()
        
        print("\nEstructura final de sucursal_entrega:")
        for column in final_columns:
            print(f"  - {column[1]} ({column[2]})")
        
        # Verificar datos
        cursor.execute("SELECT COUNT(*) FROM sucursal_entrega")
        count = cursor.fetchone()[0]
        print(f"\nTotal de sucursales: {count}")
        
        conn.close()
        return True
        
    except sqlite3.Error as e:
        print(f"ERROR de SQLite: {e}")
        if conn:
            conn.close()
        return False
    except Exception as e:
        print(f"ERROR inesperado: {e}")
        if conn:
            conn.close()
        return False

if __name__ == "__main__":
    print("Iniciando correccion de tabla sucursal_entrega...")
    print("=" * 50)
    
    if fix_sucursal_entrega_table():
        print("\nCorreccion completada exitosamente!")
        print("La aplicacion Flask ahora deberia funcionar correctamente.")
    else:
        print("\nError en la correccion.")
        print("Por favor, revisa los mensajes de error anteriores.")
    
    print("=" * 50)
