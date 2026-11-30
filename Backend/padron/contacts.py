def family_contacts(jugador):
    vinculos = sorted(jugador.vinculos_familiares.all(), key=lambda vinculo: (not vinculo.responsable_legal, vinculo.persona.apellido.lower()))
    return [
        {
            "nombre": vinculo.persona.nombre,
            "apellido": vinculo.persona.apellido,
            "relacion": vinculo.relacion,
            "telefono": vinculo.persona.telefono or "",
            "responsable_legal": vinculo.responsable_legal,
        }
        for vinculo in vinculos
    ]
