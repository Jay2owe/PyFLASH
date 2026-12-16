"""Unattended TIFF processing."""
def main():
    import argparse,json
    from pathlib import Path
    from . import Macro,run_pipeline
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list",action="store_true")
    parser.add_argument("--output")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--recipe")
    group.add_argument("--preset",choices=Macro.presets())
    parser.add_argument("images",nargs="*")
    args=parser.parse_args()
    if args.list:
        print(json.dumps(Macro.discover(),indent=2))
        return
    if not args.images or not args.output or not (args.recipe or args.preset):
        parser.error("Supply TIFF files, --output and --recipe or --preset")
    run_pipeline({str(i)+"-"+Path(p).stem:p for i,p in enumerate(args.images,1)},
                 args.recipe or Macro.preset(args.preset),output=args.output)
