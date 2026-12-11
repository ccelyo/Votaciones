from app.registry_client import RegistryCitizen
from app.translator import mask, translate


def citizen(documento="1012345678", nombres="Ana", apellidos="Rojas", habilitado="true"):
    return RegistryCitizen(documento, nombres, apellidos, habilitado)


def test_traduce_al_modelo_de_espivota_sin_datos_personales():
    voters, rejected = translate([citizen(), citizen("1023456789", habilitado="false")])
    assert rejected == []
    assert [(v.username, v.is_eligible) for v in voters] == [
        ("ciudadano-1012345678", True),
        ("ciudadano-1023456789", False),
    ]
    # El modelo de Espivota no lleva nombres ni apellidos.
    assert not hasattr(voters[0], "nombres")


def test_rechaza_lo_que_no_cumple_el_contrato():
    voters, rejected = translate(
        [
            citizen("10-ABC-99"),
            citizen("123"),
            citizen("1012345678"),
            citizen("1012345678"),  # duplicado
            citizen("1034567890", nombres=""),
            citizen("1045678901", habilitado="quizas"),
        ]
    )
    assert [v.username for v in voters] == ["ciudadano-1012345678"]
    assert [r.reason.split(":")[0] for r in rejected] == [
        "documento inválido",
        "documento inválido",
        "documento duplicado en el padrón del registro",
        "nombres o apellidos vacíos",
        "valor de habilitado no reconocido",
    ]


def test_el_documento_va_enmascarado_en_los_reportes():
    assert mask("1012345678") == "****5678"
    assert mask("123") == "****"
