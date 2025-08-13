#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script para corregir la columna faltante 'firma_digital' en la tabla recibo_cobro
"""

import sqlite3
import os
import shutil
from datetime import datetime

def fix_recibo_cobro_table():
    """Agregar la columna firma_digital faltante a la tabla recibo_cobro"""
    
    # Ruta de la base de datos
    db_path = os.path.join('instance', 'paqueteria.db')
    
    if not os.path.exists(db_path):
        print(f"ERROR: No se encontro la base de datos en {db_path}")
        return False
    
    # Crear backup
    backup_path = f"{db_path}.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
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
        
        # Verificar si la columna ya existe
        cursor.execute("PRAGMA table_info(recibo_cobro)")
        columns = [column[1] for column in cursor.fetchall()]
        
        if 'firma_digital' in columns:
            print("OK: La columna 'firma_digital' ya existe en la tabla recibo_cobro")
            conn.close()
            return True
        
        print("AGREGANDO columna 'firma_digital' a la tabla recibo_cobro...")
        
        # Agregar la columna faltante
        cursor.execute("""
            ALTER TABLE recibo_cobro 
            ADD COLUMN firma_digital TEXT
        """)
        
        # Confirmar cambios
        conn.commit()
        
        # Verificar que se agregó correctamente
        cursor.execute("PRAGMA table_info(recibo_cobro)")
        columns_after = [column[1] for column in cursor.fetchall()]
        
        if 'firma_digital' in columns_after:
            print("EXITO: Columna 'firma_digital' agregada exitosamente")
            
            # Mostrar estructura actualizada
            print("\nEstructura actualizada de recibo_cobro:")
            cursor.execute("PRAGMA table_info(recibo_cobro)")
            for column in cursor.fetchall():
                print(f"  - {column[1]} ({column[2]})")
            
            conn.close()
            return True
        else:
            print("ERROR: La columna no se agrego correctamente")
            conn.close()
            return False
            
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
    print("Iniciando correccion de tabla recibo_cobro...")
    print("=" * 50)
    
    if fix_recibo_cobro_table():
        print("\nCorreccion completada exitosamente!")
        print("La aplicacion Flask ahora deberia funcionar correctamente.")
    else:
        print("\nError en la correccion.")
        print("Por favor, revisa los mensajes de error anteriores.")
    
    print("=" * 50)
