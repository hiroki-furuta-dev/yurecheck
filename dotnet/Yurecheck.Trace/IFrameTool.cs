using System.Threading.Tasks;

namespace Yurecheck.Trace
{
    public interface IFrameTool : ISpringTool
    {
        Task Frame(double dt);
    }
}
