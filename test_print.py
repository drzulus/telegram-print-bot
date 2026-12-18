from printer import print_file, printer_status


print(
    printer_status()
)


print(
    print_file(
        "/tmp/test.pdf",
        copies=1
    )
)
