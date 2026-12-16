"""Receipt-compatible JSON actions for the optional PyFLASH imaging workflow."""


def commands():
    """List image operations, units, defaults and named filter recipes."""
    from .imaging import Macro
    return {"commands":Macro.discover(),"recipes":{key:Macro.preset(key).to_dict(resolved=True)
                                                   for key in Macro.presets()}}


def measure(*,project_file=None,manifest=None,channels=None,settings=None,destination=None):
    """Measure a project or sample CSV. Omit both to analyse the synthetic fields.

    Supply a settings dictionary with detection, signal, method, threshold,
    optional model_options, recorded macro and measurements. A saved project carries its own
    settings. The returned records include every numerical table. A new
    destination adds CSV, workbook, label TIFFs and a portable project.
    """
    from pathlib import Path
    from .imaging import Macro, Project, demo_data, read_manifest
    if project_file is not None:
        if any(v is not None for v in (manifest,channels,settings)):
            raise ValueError("Use the saved project on its own")
        project=Project.load(project_file)
    else:
        fields=read_manifest(manifest,channels=channels) if manifest is not None else demo_data()
        options=dict(settings) if settings is not None else dict(threshold=100)
        if manifest is not None and settings is None:
            raise ValueError("Choose measurement settings for external images")
        if options.keys()-{"signal","detection","threshold","min_size","max_size","macro","method",
                           "model_options","measurements","z_range","connectivity","exclude_xy_edges"}:
            raise ValueError("Unknown imaging options")
        if "macro" in options:
            value=options["macro"]
            options["macro"]=Macro.preset(value) if isinstance(value,str) else Macro.from_dict(value)
        project=Project(fields,options)
    result=project.run()
    if destination is not None:
        folder=result.export(destination,excel=True)
        project.save(Path(folder)/"project.pyflash")
    return {"settings":result.settings,"tables":{name:result.to_dataframe(name).to_dict("records")
                                                 for name in result.table_names},"destination":destination}
