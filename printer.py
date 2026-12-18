import re
import socket
import subprocess


from config import (
    PRINTER_NAME,
    PRINTER_IP,
    IPP_PORT,
    IPP_PATH
)


IPP_URI = (
    f"ipp://{PRINTER_IP}:"
    f"{IPP_PORT}"
    f"{IPP_PATH}"
)


def network_available(
    timeout=3
):

    try:

        with socket.create_connection(
            (
                PRINTER_IP,
                IPP_PORT
            ),
            timeout=timeout
        ):

            return True

    except OSError:

        return False


def get_ipp_attributes():

    result = subprocess.run(
        [
            "ipptool",
            "-tv",
            IPP_URI,
            "get-printer-attributes.test"
        ],

        capture_output=True,

        text=True,

        timeout=15
    )

    output = (
        result.stdout
        + "\n"
        + result.stderr
    )

    if result.returncode != 0:

        raise RuntimeError(
            output.strip()
        )

    return output


def extract_attribute(
    output,
    name
):

    pattern = (
        rf"^\s*{re.escape(name)}"
        r"\s+\([^)]+\)\s*=\s*(.+)$"
    )

    match = re.search(
        pattern,
        output,
        re.MULTILINE
    )

    if match:

        return match.group(1).strip()

    return None


def printer_status():

    status = {

        "network":
            False,

        "ipp":
            False,

        "state":
            "unknown",

        "state_reason":
            "unknown",

        "accepting_jobs":
            False,

        "toner":
            None,

        "queue":
            None,

        "model":
            None,

        "media_ready":
            None,

        "error":
            None
    }

    if not network_available():

        return status

    status["network"] = True

    try:

        output = get_ipp_attributes()

    except Exception as e:

        status["error"] = str(e)

        return status

    status["ipp"] = True

    status["state"] = (
        extract_attribute(
            output,
            "printer-state"
        )
        or "unknown"
    )

    status["state_reason"] = (
        extract_attribute(
            output,
            "printer-state-reasons"
        )
        or "unknown"
    )

    accepting = extract_attribute(
        output,
        "printer-is-accepting-jobs"
    )

    status["accepting_jobs"] = (
        accepting == "true"
    )

    toner = extract_attribute(
        output,
        "marker-levels"
    )

    if toner:

        try:

            status["toner"] = int(
                toner.split(",")[0].strip()
            )

        except ValueError:

            pass

    queue = extract_attribute(
        output,
        "queued-job-count"
    )

    if queue:

        try:

            status["queue"] = int(
                queue.split(",")[0].strip()
            )

        except ValueError:

            pass

    status["model"] = extract_attribute(
        output,
        "printer-make-and-model"
    )

    status["media_ready"] = extract_attribute(
        output,
        "media-ready"
    )

    return status


def printer_ready():

    status = printer_status()

    if not status["network"]:

        return (
            False,
            "Принтер недоступен по сети."
        )

    if not status["ipp"]:

        return (
            False,
            "IPP-сервис принтера недоступен."
        )

    if status["state"] != "idle":

        return (
            False,
            (
                "Принтер не готов. "
                f"Состояние: "
                f"{status['state']}"
            )
        )

    if not status["accepting_jobs"]:

        return (
            False,
            "Принтер не принимает задания."
        )

    return (
        True,
        None
    )


def print_file(
    filename,
    copies=1,
    pages=None,
    orientation="portrait"
):

    cmd = [
        "lp",

        "-d",
        PRINTER_NAME,

        "-o",
        f"copies={copies}",

        "-o",
        "media=A4"
    ]

    if pages:

        cmd.extend(
            [
                "-o",
                f"page-ranges={pages}"
            ]
        )

    if orientation == "landscape":

        cmd.extend(
            [
                "-o",
                "orientation-requested=landscape"
            ]
        )

    else:

        cmd.extend(
            [
                "-o",
                "orientation-requested=portrait"
            ]
        )

    cmd.append(
        filename
    )

    result = subprocess.run(
        cmd,

        capture_output=True,

        text=True,

        timeout=60
    )

    if result.returncode != 0:

        raise RuntimeError(
            result.stderr.strip()
            or "CUPS не смог принять задание."
        )

    output = result.stdout.strip()

    # Обычно CUPS возвращает:
    #
    # request id is Pantum-M6507-123
    # (1 file(s))
    #
    match = re.search(
        r"request id is\s+(\S+)",
        output,
        re.IGNORECASE
    )

    cups_job_id = None

    if match:

        cups_job_id = match.group(1)

    return {
        "output": output,
        "cups_job_id": cups_job_id
    }


def cancel_print_job(
    cups_job_id
):

    if not cups_job_id:

        return False, "Неизвестен ID задания CUPS."

    result = subprocess.run(
        [
            "cancel",
            cups_job_id
        ],

        capture_output=True,

        text=True,

        timeout=30
    )

    if result.returncode != 0:

        return (
            False,
            result.stderr.strip()
            or
            "CUPS не смог отменить задание."
        )

    return True, None


def is_cups_job_active(
    cups_job_id
):

    if not cups_job_id:

        return False

    result = subprocess.run(
        [
            "lpstat",
            "-W",
            "not-completed",
            "-o",
            PRINTER_NAME
        ],

        capture_output=True,

        text=True,

        timeout=30
    )

    if result.returncode != 0:

        return False

    return cups_job_id in result.stdout


def printer_queue():

    result = subprocess.run(
        [
            "lpstat",
            "-o",
            PRINTER_NAME
        ],

        capture_output=True,

        text=True
    )

    return result.stdout.strip()
